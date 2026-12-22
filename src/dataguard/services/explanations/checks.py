"""Stage 3: the symbolic checks of an explanation (grounding).

Design pattern: Strategy. Each check looks at one kind of mistake and returns readable
messages; an explanation is accepted only when every check passes.

A sentence is about exactly one fact, and its content must come from that fact. This is
stricter than "the number is somewhere in the report": two scores cannot be exchanged.

What the checks cannot decide is the meaning of free words ("a solid result"). The words that
change a claim without any number or name (negations, quantities such as "most", judgements such
as "suitable") are therefore allowed only when the fact uses them too.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from dataguard.domain.assessment import FAIL, NOT_ASSESSABLE, PASS, WARN
from dataguard.domain.explanation import Fact, Sentence
from dataguard.domain.ontology_change import CheckResult
from dataguard.services.matching.ontology_terms import OntologyTerms, words
from dataguard.services.namespaces import local_name

NUMBER = re.compile(r"(\d+(?:[.,]\d+)*)\s*(%|percent\b)?")
NUMBER_WORDS = {
    word: str(value)
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    )
}
RULE_ID = re.compile(r"\b[A-Z]{1,3}\d+\b")
# Words that can only be a name: order_id, schema:seller, orders.csv, unitPrice, https://...
TECHNICAL_NAME = re.compile(r"\w+://\S+|\w+:\w+|\w+_\w+|\w+\.[a-z]{2,4}\b|\b[a-z]+[A-Z]\w*")
QUOTED = re.compile(r"[\"“”`]([^\"“”`]+)[\"“”`]")
VERDICT_WORDS = {
    NOT_ASSESSABLE: re.compile(r"\bnot assessable\b", re.IGNORECASE),
    PASS: re.compile(r"\bpass(es|ed|ing)?\b", re.IGNORECASE),
    WARN: re.compile(r"\bwarn(s|ed|ing|ings)?\b", re.IGNORECASE),
    FAIL: re.compile(r"\bfail(s|ed|ing|ure|ures)?\b", re.IGNORECASE),
}
NEGATION = re.compile(
    r"\b(no|not|none|never|nothing|neither|nor|without|cannot|lacks?|missing)\b|n['’]t\b",
    re.IGNORECASE,
)
CLAIM_WORDS = re.compile(
    r"\b(all|every|each|always|most|majority|many|few|several|some|half|third|quarter|dozens?|"
    r"hundreds?|thousands?|twice|double|only|except|"
    r"fit|unfit|suitable|unsuitable|usable|unusable|reliable|unreliable|ready|safe|correct|"
    r"perfect|clean|valid|invalid)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Report:
    """What the checks compare a sentence with: the facts and the words of the ontology."""

    facts: dict[str, Fact]
    concepts: frozenset[str]
    names: frozenset[str]

    @classmethod
    def of(cls, facts: Iterable[Fact], terms: OntologyTerms, names: Iterable[str]) -> "Report":
        """``names`` are the labels of the dimensions, profiles and constraints."""
        return cls(
            {fact.id: fact for fact in facts},
            frozenset(_concept_names(terms)),
            frozenset(name.lower() for name in names),
        )


class GroundingCheck(ABC):
    """One rule that an explanation must respect."""

    name: str

    @abstractmethod
    def problems(self, sentences: Sequence[Sentence], report: Report) -> list[str]:
        """Return a message for each problem. An empty list means that the check passed."""


class SentenceCheck(GroundingCheck):
    """A check that compares each sentence with the text of its own fact."""

    def problems(self, sentences: Sequence[Sentence], report: Report) -> list[str]:
        """Run the check on every sentence whose fact exists."""
        return [
            f"sentence {number}: {problem}"
            for number, sentence in enumerate(sentences, start=1)
            if (fact := report.facts.get(sentence.fact)) is not None
            for problem in self.compare(sentence.text, fact, report)
        ]

    @abstractmethod
    def compare(self, text: str, fact: Fact, report: Report) -> list[str]:
        """Return what the sentence says and its fact does not."""


class CitationCheck(GroundingCheck):
    """Every sentence names an existing fact, and no required fact is left out."""

    name = "citations"

    def problems(self, sentences: Sequence[Sentence], report: Report) -> list[str]:
        """Compare the cited facts with the existing and the required ones."""
        cited = {sentence.fact for sentence in sentences}
        problems = [
            f"sentence {number}: there is no fact '{sentence.fact}'"
            for number, sentence in enumerate(sentences, start=1)
            if sentence.fact not in report.facts
        ]
        problems += [
            f"the required fact {fact.id} is left out"
            for fact in report.facts.values()
            if fact.required and fact.id not in cited
        ]
        return problems


class NumberCheck(SentenceCheck):
    """Every number, in digits or as a word, is in the fact with the same unit."""

    name = "numbers"

    def compare(self, text: str, fact: Fact, report: Report) -> list[str]:
        """A percentage only matches a percentage, a count only a count."""
        allowed = numbers_in(fact.text)
        return [f"the number {n} is not in {fact.id}" for n in sorted(numbers_in(text) - allowed)]


class NameCheck(SentenceCheck):
    """Every rule, dimension, purpose, column and technical name is in the fact."""

    name = "names"

    def compare(self, text: str, fact: Fact, report: Report) -> list[str]:
        """Look for names of the ontology and for words that can only be a name."""
        fact_text = fact.text.lower()
        found = {m.group() for p in (RULE_ID, TECHNICAL_NAME) for m in p.finditer(text)}
        found |= {m.group(1).strip() for m in QUOTED.finditer(text)}
        found |= {name for name in report.names if _contains(text, name)}
        return [
            f"the name '{name}' is not in {fact.id}"
            for name in sorted(found)
            if not _contains(fact_text, name.lower().rstrip(".,"))
        ]


class ConceptCheck(SentenceCheck):
    """Every ontology concept that is mentioned is in the report."""

    name = "concepts"

    def compare(self, text: str, fact: Fact, report: Report) -> list[str]:
        """A concept may come from any fact, because words such as "order" are everywhere."""
        everything = " ".join(f.text for f in report.facts.values())
        return [
            f"the concept '{concept}' is not in the report"
            for concept in sorted(report.concepts)
            if _contains(text, concept) and not _contains(everything, concept)
        ]


class VerdictCheck(SentenceCheck):
    """A verdict is repeated as it is, and no other verdict is mentioned."""

    name = "verdicts"

    def compare(self, text: str, fact: Fact, report: Report) -> list[str]:
        """Compare the verdict words of the sentence with those of the fact."""
        said, true = _verdicts(text), _verdicts(fact.text)
        problems = [f"the verdict {v} is not in {fact.id}" for v in sorted(said - true)]
        problems += [f"the verdict {v} of {fact.id} is not mentioned" for v in sorted(true - said)]
        return problems


class ClaimWordCheck(SentenceCheck):
    """Words that change the claim are used only when the fact uses them."""

    name = "claims"

    def compare(self, text: str, fact: Fact, report: Report) -> list[str]:
        """A negation may be neither added nor dropped; other claim words may not be added."""
        problems = []
        if bool(NEGATION.search(text)) != bool(NEGATION.search(fact.text)):
            problems.append(f"it adds or drops a negation compared with {fact.id}")
        allowed = {m.group().lower() for m in CLAIM_WORDS.finditer(fact.text)}
        used = {m.group().lower() for m in CLAIM_WORDS.finditer(text)}
        problems += [
            f"the word '{w}' makes a claim not in {fact.id}" for w in sorted(used - allowed)
        ]
        return problems


def default_checks() -> tuple[GroundingCheck, ...]:
    """Every check, in the order in which the results are shown."""
    return (
        CitationCheck(),
        NumberCheck(),
        NameCheck(),
        ConceptCheck(),
        VerdictCheck(),
        ClaimWordCheck(),
    )


def verify(
    sentences: Sequence[Sentence], report: Report, checks: Sequence[GroundingCheck]
) -> list[CheckResult]:
    """Run every check and return all the results, so one repair can fix everything."""
    results = []
    for check in checks:
        problems = check.problems(sentences, report)
        results.append(CheckResult(check.name, not problems, tuple(problems)))
    return results


def numbers_in(text: str) -> set[str]:
    """The numbers of a text in one form: ``92.70 percent`` and ``92.7%`` are the same.

    The digits of names such as ``C5`` are not numbers. "One" always counts as 1, also in
    "one of the rules": a sentence that uses it needs a fact with 1 or "one".
    """
    for pattern in (RULE_ID, TECHNICAL_NAME):
        text = pattern.sub(" ", text)
    numbers = {
        _plain(match.group(1)) + ("%" if match.group(2) else "") for match in NUMBER.finditer(text)
    }
    found_words = set(re.findall(r"[a-z]+", text.lower()))
    return numbers | {value for word, value in NUMBER_WORDS.items() if word in found_words}


def _plain(number: str) -> str:
    """Remove thousands commas, zeros at the end of the decimals, and zeros at the start."""
    number = number.replace(",", "")
    if number.count(".") == 1:
        number = number.rstrip("0").rstrip(".")
    return number.lstrip("0") or "0" if "." not in number else number


def _verdicts(text: str) -> set[str]:
    return {verdict for verdict, pattern in VERDICT_WORDS.items() if pattern.search(text)}


def _contains(text: str, name: str) -> bool:
    """Tell whether a text has a name as whole words, also in the plural."""
    return re.search(rf"(?<!\w){re.escape(name)}s?(?!\w)", text, re.IGNORECASE) is not None


def _concept_names(terms: OntologyTerms) -> set[str]:
    """The names of the classes, relations and properties that describe shop data."""
    iris = set(terms.entity_classes)
    iris |= {subclass for c in terms.entity_classes for subclass in terms.subclasses(c)}
    names = {words(terms.label(iri)) for iri in iris}
    names |= {words(local_name(relation.iri)) for relation in terms.relations}
    for class_iri in terms.entity_classes:
        names |= {words(local_name(prop.iri)) for prop in terms.properties_of(class_iri)}
    return names
