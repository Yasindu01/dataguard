"""Stage 2: the prompt sent to the language model and the fixed schema of its answer.

The model must give five parts. The Turtle is the change itself; the query and the two small
examples let the checks prove that the change answers the curator's question.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass

from dataguard.adapters.llm.prompt_builder import (
    ColumnSample,
    OntologyTerm,
    render_refinement_prompt,
)
from dataguard.domain.ontology_change import Proposal, Round

TASK = (
    "You extend an e-commerce data-quality ontology. Propose the smallest addition, written in "
    "Turtle, that lets the ontology answer the curator's competency question. Also write a "
    "SPARQL SELECT query that answers the question, a tiny positive example graph in Turtle "
    "where the query must return a result, a tiny negative example graph where it must return "
    "nothing, and a one-paragraph rationale. Follow the naming rules. In a repair round, fix "
    "every failed check of your previous answer."
)

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "turtle": {"type": "string", "minLength": 1},
        "sparql": {"type": "string", "minLength": 1},
        "positive_example": {"type": "string"},
        "negative_example": {"type": "string"},
        "rationale": {"type": "string"},
    },
    "required": ["turtle", "sparql", "positive_example", "negative_example", "rationale"],
    "additionalProperties": False,
}

PREFIXES = {
    "dg": "https://github.com/Yasindu01/dataguard/ontology#",
    "schema": "https://schema.org/",
    "dqv": "http://www.w3.org/ns/dqv#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
}


def turtle_prefixes() -> str:
    """The prefix lines that are added in front of every Turtle part of an answer."""
    return "".join(f"@prefix {name}: <{iri}> .\n" for name, iri in PREFIXES.items())


def naming_rules(next_constraint: str) -> list[str]:
    """The rules the model must follow. The checks test the same rules."""
    prefixes = ", ".join(f"{name}: <{iri}>" for name, iri in PREFIXES.items())
    return [
        f"These prefixes are already declared and may be used: {prefixes}.",
        "Reuse a schema.org or DQV term when one fits. Create a new term only for a real gap.",
        "Create new terms only in the dg: namespace. Never redefine a schema.org or DQV term.",
        "Every new term has an rdfs:label and an rdfs:comment that names the gap it fills.",
        "Class names are UpperCamelCase; property names are lowerCamelCase.",
        f"A new quality rule is a dg:QualityConstraint named {next_constraint} with dg:onClass, "
        "dg:constraintType, dg:severity and dg:measuresDimension (plus dg:onProperty and "
        "dg:value when the type needs them).",
        "The query is a SPARQL SELECT query; its first column is the answer.",
        "The examples use only the ontology terms and IRIs in http://example.org/.",
    ]


@dataclass(frozen=True)
class Request:
    """What the curator asked for. ``column`` is set for the unmapped-column trigger."""

    question: str
    note: str = ""
    column: ColumnSample | None = None

    @property
    def text(self) -> str:
        """The words used to find the nearby ontology terms."""
        column = self.column.name if self.column else ""
        return " ".join(part for part in (self.question, self.note, column) if part)


def build_prompt(
    request: Request,
    terms: Sequence[OntologyTerm],
    next_constraint: str,
    previous: Round | None = None,
) -> str:
    """Render the prompt of one round. A repair round also gets the previous answer."""
    columns = [request.column] if request.column else []
    previous_part: dict[str, object] | None = None
    if previous is not None:
        previous_part = {
            "answer": None if previous.proposal is None else asdict(previous.proposal),
            "failed_checks": previous.failures(),
        }
    return render_refinement_prompt(
        TASK,
        {"competency_question": request.question, "note": request.note},
        naming_rules(next_constraint),
        columns,
        terms,
        previous_part,
    )


def read_answer(answer: dict[str, str]) -> Proposal:
    """Turn the checked JSON answer into a proposal."""
    return Proposal(
        turtle=answer["turtle"],
        sparql=answer["sparql"],
        positive_example=answer["positive_example"],
        negative_example=answer["negative_example"],
        rationale=answer["rationale"],
    )
