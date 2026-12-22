"""Stage 3: the symbolic checks of a proposal.

Design pattern: Strategy. Every check is a class with the same method, ``run``, which returns
its own ``CheckResult`` with readable messages. The loop runs them in order and does not need
to know what each one tests:

1. syntax: the Turtle, the two examples and the SPARQL parse;
2. namespace and conventions: only ``dg:`` terms are created, nothing of schema.org or DQV is
   redefined, every new term has a label and a comment;
3. reuse: a new term must not repeat an existing one (same label, or a very similar label);
4. constraints: a new ``dg:QualityConstraint`` is complete and compiles to SHACL;
5. consistency: HermiT finds no contradiction and no unsatisfiable class;
6. competency question: the query answers on the positive example and not on the negative one;
7. regression: the existing competency questions still give their expected answers.

The syntax check also builds the graphs that the other checks use. When it fails, there is
nothing to give to the other checks, so they do not run.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.namespace import SKOS
from rdflib.plugins.sparql import prepareQuery

from dataguard.adapters.embeddings.base import EmbeddingModel
from dataguard.domain.ontology_change import CheckResult, Proposal
from dataguard.services.competency_questions import answer, check_competency_questions
from dataguard.services.constraints import ConstraintError
from dataguard.services.matching.ontology_terms import words
from dataguard.services.namespaces import DG, SCHEMA, short_name
from dataguard.services.reasoner import JavaNotFoundError, run_hermit
from dataguard.services.refinement.context import ontology_terms
from dataguard.services.refinement.prompt import turtle_prefixes
from dataguard.services.shacl_compiler import compile_shapes

EXAMPLE_PREFIX = "@prefix ex: <http://example.org/> .\n"
TERM_TYPES = (OWL.Class, OWL.DatatypeProperty, OWL.ObjectProperty, RDF.Property)
CONSTRAINT_PARTS = (DG.onClass, DG.constraintType, DG.severity, DG.measuresDimension)

# The only statements a proposal may add about a term it did not create.
ALLOWED_ON_EXISTING = frozenset({SKOS.altLabel, SCHEMA.domainIncludes, SCHEMA.rangeIncludes})


@dataclass
class Candidate:
    """A parsed proposal, with the ontology it would be added to."""

    proposal: Proposal
    ontology: Graph
    additions: Graph
    positive: Graph
    negative: Graph
    ontology_dir: Path
    notes: list[str] = field(default_factory=list)

    @cached_property
    def combined(self) -> Graph:
        """The ontology with the additions."""
        return self.ontology + self.additions

    @cached_property
    def new_terms(self) -> list[URIRef]:
        """The IRIs that the additions describe and the ontology does not know yet."""
        known = set(self.ontology.subjects())
        subjects = {s for s in self.additions.subjects() if isinstance(s, URIRef)}
        return sorted(subjects - known, key=str)


class VerificationCheck(ABC):
    """One symbolic check of a candidate."""

    name: str

    @abstractmethod
    def run(self, candidate: Candidate) -> CheckResult:
        """Check the candidate and explain the result."""

    def passed(self, message: str) -> CheckResult:
        """A passed result with one message."""
        return CheckResult(self.name, True, (message,))

    def failed(self, messages: Sequence[str]) -> CheckResult:
        """A failed result with every problem found."""
        return CheckResult(self.name, False, tuple(messages))


class SyntaxCheck:
    """1. The Turtle, the examples and the query must parse; the query must be a SELECT."""

    name = "syntax"

    def parse(
        self, proposal: Proposal, ontology: Graph, ontology_dir: Path
    ) -> tuple[CheckResult, Candidate | None]:
        """Parse every part. Return the result and, when it passed, the candidate."""
        problems: list[str] = []
        additions = _parse_turtle(proposal.turtle, "the Turtle", problems)
        positive = _parse_turtle(proposal.positive_example, "the positive example", problems)
        negative = _parse_turtle(proposal.negative_example, "the negative example", problems)
        try:
            query = prepareQuery(proposal.sparql)
            if query.algebra.name != "SelectQuery":
                problems.append("the query must be a SELECT query")
        except Exception as error:  # rdflib raises several kinds of parse errors
            problems.append(f"the SPARQL does not parse: {_first_line(error)}")
        if additions is not None and len(additions) == 0:
            problems.append("the Turtle adds nothing")
        if problems or additions is None or positive is None or negative is None:
            return CheckResult(self.name, False, tuple(problems)), None
        candidate = Candidate(proposal, ontology, additions, positive, negative, ontology_dir)
        return CheckResult(self.name, True, ("the Turtle and the query parse",)), candidate


class ConventionCheck(VerificationCheck):
    """2. Only ``dg:`` terms are created, nothing is redefined, new terms are documented."""

    name = "namespace and conventions"

    def run(self, candidate: Candidate) -> CheckResult:
        """Look at the subject of every added statement."""
        problems = []
        new_terms = set(candidate.new_terms)
        for subject, predicate, _ in candidate.additions:
            if not isinstance(subject, URIRef):
                continue  # a blank node, for example an OWL restriction
            if subject in new_terms:
                if not str(subject).startswith(str(DG)):
                    problems.append(f"{subject} is created outside the dg: namespace")
            elif predicate not in ALLOWED_ON_EXISTING:
                problems.append(
                    f"{short_name(subject)} already exists: it must not be redefined "
                    f"(the proposal adds {short_name(str(predicate))})"
                )
        for term in sorted(new_terms, key=str):
            for part, name in ((RDFS.label, "rdfs:label"), (RDFS.comment, "rdfs:comment")):
                if candidate.additions.value(term, part) is None:
                    problems.append(f"{short_name(term)} has no {name}")
        if problems:
            return self.failed(sorted(set(problems)))
        return self.passed("only new dg: terms are created, each with a label and a comment")


class ReuseCheck(VerificationCheck):
    """3. A new class or property must not repeat an existing term."""

    name = "reuse"

    def __init__(self, embeddings: EmbeddingModel, threshold: float) -> None:
        """Keep the embedding model and the similarity that means "the same term"."""
        self._embeddings = embeddings
        self._threshold = threshold

    def run(self, candidate: Candidate) -> CheckResult:
        """Compare the label of every new term with every existing label and synonym."""
        existing = _labels(candidate.ontology, ontology_terms(candidate.ontology))
        new = _labels(candidate.additions, _defined_terms(candidate))
        if not new or not existing:
            return self.passed("no new class or property to compare")
        scores = self._embeddings.similarities([n[1] for n in new], [e[1] for e in existing])
        problems = []
        for row, (term, label) in enumerate(new):
            best = int(scores[row].argmax())
            other, other_label = existing[best]
            if label == other_label:
                reason = f"has the same label as {other}"
            elif scores[row, best] >= self._threshold:
                reason = (
                    f"is very close to {other} ('{other_label}', "
                    f"similarity {scores[row, best]:.2f})"
                )
            else:
                continue
            problems.append(
                f"{short_name(term)} ('{label}') {reason}: reuse the existing term instead"
            )
        if problems:
            return self.failed(sorted(set(problems)))
        return self.passed("no new term repeats an existing one")


class ConstraintCheck(VerificationCheck):
    """4. A new constraint has the required parts and compiles to SHACL."""

    name = "constraints"

    def run(self, candidate: Candidate) -> CheckResult:
        """Check the parts of every new constraint, then compile all constraints."""
        constraints = sorted(
            (
                c
                for c in candidate.additions.subjects(RDF.type, DG.QualityConstraint)
                if isinstance(c, URIRef)
            ),
            key=str,
        )
        problems = [
            f"{short_name(constraint)} has no {short_name(part)}"
            for constraint in constraints
            for part in CONSTRAINT_PARTS
            if candidate.combined.value(constraint, part) is None
        ]
        if not problems:
            try:
                compile_shapes(candidate.combined)
            except (ConstraintError, ValueError, TypeError) as error:
                problems.append(f"the constraints do not compile to SHACL: {error}")
        if problems:
            return self.failed(problems)
        if not constraints:
            return self.passed("no new constraint; the existing ones still compile")
        return self.passed(f"{len(constraints)} new constraint(s) complete and compiled")


class ConsistencyCheck(VerificationCheck):
    """5. HermiT finds no contradiction and no class that can never have an individual."""

    name = "consistency"

    def run(self, candidate: Candidate) -> CheckResult:
        """Run the reasoner on the ontology with the additions."""
        try:
            result = run_hermit(candidate.combined)
        except JavaNotFoundError as error:
            return self.failed([str(error)])
        if not result.is_consistent:
            return self.failed(["HermiT finds the ontology with the additions inconsistent"])
        if result.unsatisfiable_classes:
            names = ", ".join(sorted(short_name(c) for c in result.unsatisfiable_classes))
            return self.failed([f"these classes can never have an individual: {names}"])
        return self.passed("HermiT finds the ontology with the additions consistent")


class CompetencyQuestionCheck(VerificationCheck):
    """6. The query answers the question on the positive example only."""

    name = "competency question"

    def run(self, candidate: Candidate) -> CheckResult:
        """Run the query on the ontology with the additions and each example."""
        try:
            positive = answer(candidate.proposal.sparql, candidate.combined + candidate.positive)
            negative = answer(candidate.proposal.sparql, candidate.combined + candidate.negative)
        except Exception as error:  # a query can parse and still fail when it runs
            return self.failed([f"the query cannot run: {_first_line(error)}"])
        problems = []
        if not positive:
            problems.append("the query returns nothing on the positive example")
        if negative:
            problems.append(
                f"the query returns {sorted(negative)} on the negative example, "
                "where it must return nothing"
            )
        if problems:
            return self.failed(problems)
        return self.passed(
            f"the query returns {len(positive)} result(s) on the positive example "
            "and none on the negative one"
        )


class RegressionCheck(VerificationCheck):
    """7. Every existing competency question still gives its expected answer."""

    name = "regression"

    def run(self, candidate: Candidate) -> CheckResult:
        """Run the whole competency-question suite on the ontology with the additions."""
        problems = check_competency_questions(candidate.ontology_dir, candidate.combined)
        if problems:
            return self.failed(problems)
        return self.passed("every existing competency question gives its expected answer")


def default_checks(embeddings: EmbeddingModel, reuse_threshold: float) -> list[VerificationCheck]:
    """Checks 2 to 7, in the order they run after the syntax check."""
    return [
        ConventionCheck(),
        ReuseCheck(embeddings, reuse_threshold),
        ConstraintCheck(),
        ConsistencyCheck(),
        CompetencyQuestionCheck(),
        RegressionCheck(),
    ]


def verify(
    proposal: Proposal,
    ontology: Graph,
    ontology_dir: Path,
    checks: Sequence[VerificationCheck],
) -> tuple[CheckResult, ...]:
    """Run the syntax check, then every other check when the syntax passed."""
    syntax, candidate = SyntaxCheck().parse(proposal, ontology, ontology_dir)
    if candidate is None:
        return (syntax,)
    return (syntax, *(check.run(candidate) for check in checks))


def _parse_turtle(text: str, part: str, problems: list[str]) -> Graph | None:
    """Parse Turtle with the usual prefixes already declared, or record why it fails."""
    try:
        return Graph().parse(data=turtle_prefixes() + EXAMPLE_PREFIX + text, format="turtle")
    except Exception as error:  # rdflib raises several kinds of parse errors
        problems.append(f"{part} does not parse: {_first_line(error)}")
        return None


def _first_line(error: Exception) -> str:
    """The first line of an error message, which is the readable part."""
    text = str(error).strip()
    return text.splitlines()[0] if text else type(error).__name__


def _defined_terms(candidate: Candidate) -> list[URIRef]:
    """The new terms that the additions declare as a class or a property."""
    return [
        term
        for term in candidate.new_terms
        if any((term, RDF.type, t) in candidate.additions for t in TERM_TYPES)
    ]


def _labels(graph: Graph, terms: Sequence[URIRef]) -> list[tuple[URIRef, str]]:
    """Every label and synonym of the terms, as lower-case words."""
    labels = []
    for term in terms:
        for label in (*graph.objects(term, RDFS.label), *graph.objects(term, SKOS.altLabel)):
            labels.append((term, words(str(label))))
    return labels
