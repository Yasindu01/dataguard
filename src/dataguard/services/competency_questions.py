"""The competency-question suite: every CQ with the answer it must give on a test graph.

The suite is kept next to the queries in ``ontology/cq/``:

- ``cqN.rq``: the SPARQL query of each question;
- ``test_graph.ttl``: a small hand-written graph;
- ``expected_answers.json``: the IRIs each query must return on that graph. ``exact`` means
  exactly these answers; ``at_least`` means these answers must stay and more are allowed. CQ5
  and CQ6 ask about the constraints themselves, so a new constraint may add an answer to them.

It is used as a regression test: a change of the ontology (a published proposal or a
rollback) is refused when any question stops giving its expected answer.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph
from rdflib.query import ResultRow


def answer(query: str, graph: Graph) -> set[str]:
    """Run a SELECT query and return the IRIs (or values) of its first column."""
    rows = graph.query(query)
    return {str(row[0]) for row in rows if isinstance(row, ResultRow)}


@dataclass(frozen=True)
class ExpectedAnswer:
    """What one question must return on the test graph."""

    answers: frozenset[str]
    exact: bool


def expected_answers(ontology_dir: Path) -> dict[str, ExpectedAnswer]:
    """The expected answer of every competency question."""
    text = (ontology_dir / "cq" / "expected_answers.json").read_text(encoding="utf-8")
    return {
        question: ExpectedAnswer(frozenset(item["answers"]), item["match"] == "exact")
        for question, item in json.loads(text).items()
        if not question.startswith("_")
    }


def check_competency_questions(ontology_dir: Path, ontology: Graph) -> list[str]:
    """Run every question on the ontology plus the test graph.

    Return one message for each question whose answer is wrong. An empty list means that
    the ontology still answers every question as expected.
    """
    data = Graph().parse(ontology_dir / "cq" / "test_graph.ttl", format="turtle")
    combined = ontology + data
    problems = []
    for question, expected in sorted(expected_answers(ontology_dir).items()):
        query = (ontology_dir / "cq" / f"{question}.rq").read_text(encoding="utf-8")
        try:
            found = answer(query, combined)
        except Exception as error:  # a broken query is a failed question, not a crash
            problems.append(f"{question.upper()} cannot run: {error}")
            continue
        missing = sorted(expected.answers - found)
        extra = sorted(found - expected.answers) if expected.exact else []
        if missing or extra:
            problems.append(
                f"{question.upper()} gives a different answer (missing: {missing}, extra: {extra})"
            )
    return problems
