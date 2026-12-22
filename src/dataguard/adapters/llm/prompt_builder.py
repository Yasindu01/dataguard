"""Builds every prompt that is sent to a language model, and protects the data.

A prompt may contain only:

- column names,
- labels and comments of ontology terms,
- at most five masked sample values per column,
- for the ontology refinement loop: the curator's own request and note, the fixed naming
  rules, and the model's own previous answer with the messages of the checks it failed;
- for the explanation of a report: scores, counts, verdicts, and the names of rules, concepts
  and columns.

No cell value is ever sent unmasked.

Masking keeps the shape of a value and hides its content: each digit becomes ``9``, each
letter becomes ``a``, and separators stay. A date keeps its letters too (such as the ``T`` in
``2025-03-02T10:24:00``), so the model can still see the date format.
"""

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

MAX_SAMPLES = 5

# A date with numbers only, with "-", "/" or "." between them, maybe followed by a time.
DATE_LIKE = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([T ]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?)?Z?")


@dataclass(frozen=True)
class ColumnSample:
    """A column name and some of its raw values. The values are masked by the builder."""

    name: str
    values: Sequence[str]


@dataclass(frozen=True)
class OntologyTerm:
    """What the model may see of an ontology term."""

    key: str
    label: str
    comment: str


def mask_value(value: str) -> str:
    """Hide the content of a value but keep its shape."""
    if DATE_LIKE.fullmatch(value):
        return re.sub(r"\d", "9", value)
    masked = []
    for character in value:
        if character.isdigit():
            masked.append("9")
        elif character.isalpha():
            masked.append("a")
        else:
            masked.append(character)
    return "".join(masked)


def masked_samples(values: Iterable[str]) -> list[str]:
    """Return at most five different masked values, leaving out empty cells."""
    samples: list[str] = []
    for value in values:
        masked = mask_value(value)
        if value and masked not in samples:
            samples.append(masked)
        if len(samples) == MAX_SAMPLES:
            break
    return samples


def build_prompt(
    task: str, columns: Sequence[ColumnSample], terms: Sequence[OntologyTerm]
) -> dict[str, object]:
    """Return the parts of a prompt as a dict, with every value masked.

    The result is plain data, so a test can check that nothing else was added.
    """
    return {
        "task": task,
        "columns": [
            {"name": column.name, "masked_samples": masked_samples(column.values)}
            for column in columns
        ],
        "ontology_terms": [
            {"key": term.key, "label": term.label, "comment": term.comment} for term in terms
        ],
    }


def render_prompt(task: str, columns: Sequence[ColumnSample], terms: Sequence[OntologyTerm]) -> str:
    """Return the prompt as the text that is sent to the model."""
    return json.dumps(build_prompt(task, columns, terms), indent=1, ensure_ascii=False)


def build_refinement_prompt(
    task: str,
    request: dict[str, str],
    rules: Sequence[str],
    columns: Sequence[ColumnSample],
    terms: Sequence[OntologyTerm],
    previous: dict[str, object] | None = None,
) -> dict[str, object]:
    """Return the parts of a refinement prompt as a dict, with every sample value masked.

    ``previous`` is the model's last answer and the failed checks, sent in a repair round.
    """
    prompt = build_prompt(task, columns, terms)
    prompt["request"] = dict(request)
    prompt["naming_rules"] = list(rules)
    if previous is not None:
        prompt["previous_round"] = previous
    return prompt


def render_refinement_prompt(
    task: str,
    request: dict[str, str],
    rules: Sequence[str],
    columns: Sequence[ColumnSample],
    terms: Sequence[OntologyTerm],
    previous: dict[str, object] | None = None,
) -> str:
    """Return the refinement prompt as the text that is sent to the model."""
    prompt = build_refinement_prompt(task, request, rules, columns, terms, previous)
    return json.dumps(prompt, indent=1, ensure_ascii=False)


def render_explanation_prompt(
    task: str,
    facts: Sequence[dict[str, object]],
    rules: Sequence[str],
    previous: dict[str, object] | None = None,
) -> str:
    """Return the prompt for an explanation as the text that is sent to the model.

    The facts come from the report and never contain a value of the data. ``previous`` is the
    model's last answer and the problems the checks found in it.
    """
    prompt: dict[str, object] = {"task": task, "facts": list(facts), "rules": list(rules)}
    if previous is not None:
        prompt["previous_round"] = previous
    return json.dumps(prompt, indent=1, ensure_ascii=False)
