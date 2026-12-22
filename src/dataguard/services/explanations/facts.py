"""Stage 1: turn the stored results of a run into short, numbered facts.

The facts are all that the language model sees of a report, and all that an explanation may
say. They hold scores, counts, names of constraints, concepts and columns, but never a value
from the data. Each fact is a correct sentence already, so the template explanation
(used when there is no model) is made of facts as well.
"""

from typing import Any

from dataguard.domain.assessment import NOT_ASSESSABLE, PASS
from dataguard.domain.explanation import Fact

TOP_RULES = 3
"""How many rules, those with the most problems first, the template mentions."""


def build_facts(summary: dict[str, Any]) -> list[Fact]:
    """The facts of one report: score and verdicts first, then the details."""
    texts = [(_overall(summary["overall_score"]), True)]
    texts += [(_verdict(v), True) for v in summary["verdicts"]]
    rules = sorted(
        (c for c in summary["constraints"] if c["results"] > 0), key=lambda c: -c["results"]
    )
    texts += [(_rule(c), False) for c in rules]
    texts += [(_dimension(d), False) for d in summary["dimensions"]]
    texts += [(text, False) for text in _coverage(summary["coverage"]["description"])]
    texts += [(text, False) for text in _broken_links(summary["unresolved_links"])]
    return [Fact(f"F{n}", text, required) for n, (text, required) in enumerate(texts, start=1)]


def template_facts(facts: list[Fact]) -> list[Fact]:
    """The facts used when there is no model: the required ones and the worst rules."""
    rules = [f for f in facts if not f.required and f.text.startswith("The rule ")]
    return [f for f in facts if f.required] + rules[:TOP_RULES]


def _overall(score: float | None) -> str:
    if score is None:
        return "The overall score could not be computed."
    return f"The overall score is {score:.1%}."


def _verdict(verdict: dict[str, Any]) -> str:
    start = f'The purpose "{verdict["label"]}" gets the verdict {verdict["verdict"]}'
    if verdict["verdict"] == NOT_ASSESSABLE:
        return f"{start}, because the data does not have {', '.join(verdict['missing'])}."
    if verdict["verdict"] == PASS:
        return f"{start}: every rule it needs is respected."
    blocking = [f"{b['label']} ({_problems(b['count'])})" for b in verdict["blocking"]]
    return f"{start}, because of {', '.join(blocking)}."


def _rule(constraint: dict[str, Any]) -> str:
    return (
        f"The rule {constraint['label']} found {_problems(constraint['results'])} "
        f"in {constraint['checked']} checked entries."
    )


def _dimension(dimension: dict[str, Any]) -> str:
    name, problems = dimension["dimension"], _problems(dimension["violations"])
    if dimension["score"] is None:
        return f"The dimension {name} could not be scored."
    return f"The dimension {name} has a score of {dimension['score']:.1%} and {problems}."


def _coverage(description: str) -> list[str]:
    """What the files contain and what they lack, as separate facts.

    One sentence with both would let an explanation drop the word "without".
    """
    texts = []
    for part in description.split("; "):
        found, _, lacking = part.partition(", without ")
        texts.append(f"The files contain {found}.")
        if lacking:
            main = found.partition(" with ")[0]
            texts.append(f"The {main} comes without {lacking}.")
    return texts


def _broken_links(links: list[dict[str, Any]]) -> list[str]:
    """One fact per column with values that point to nothing. The values are not shown."""
    counts: dict[str, int] = {}
    for link in links:
        counts[link["column"]] = counts.get(link["column"], 0) + 1
    return [
        f'The column "{column}" has {count} value{"s" if count > 1 else ""} '
        "that cannot be found in the linked file."
        for column, count in counts.items()
    ]


def _problems(count: int) -> str:
    return "1 problem" if count == 1 else f"{count} problems"
