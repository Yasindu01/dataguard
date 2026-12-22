"""Measures how many columns a proposal maps like a reference mapping written by hand."""

from dataclasses import dataclass

from dataguard.domain.mapping import DatasetMapping
from dataguard.domain.matching import MappingProposal


@dataclass(frozen=True)
class Accuracy:
    """``correct`` of the ``total`` columns of the reference were matched the same way."""

    correct: int
    total: int
    wrong: tuple[str, ...]

    @property
    def share(self) -> float:
        """The share of correct columns, from 0 to 1."""
        return self.correct / self.total if self.total else 0.0


def column_meanings(mapping: DatasetMapping) -> dict[tuple[str, str], tuple[str, str]]:
    """What each column means: (class, property), or ("link", property) for a foreign key.

    Value classes and keys are not counted: a column is judged by the value it gives.
    """
    meanings = {}
    for file in mapping.files:
        for entity in file.entities:
            for prop in entity.properties:
                meanings[(file.file, prop.column)] = (entity.target_class, prop.property)
            for key in entity.foreign_keys:
                meanings[(file.file, key.column)] = ("link", key.property)
    return meanings


def matching_accuracy(proposal: DatasetMapping, reference: DatasetMapping) -> Accuracy:
    """Compare every column of the reference with the proposal; both class and property count."""
    expected = column_meanings(reference)
    found = column_meanings(proposal)
    wrong = tuple(
        f"{file}/{column}: expected {meaning}, found {found.get((file, column))}"
        for (file, column), meaning in sorted(expected.items())
        if found.get((file, column)) != meaning
    )
    return Accuracy(len(expected) - len(wrong), len(expected), wrong)


@dataclass(frozen=True)
class ColumnResult:
    """One column: what the reference says, what was proposed, and whether they agree.

    ``None`` means "unmapped". A reference leaves a column unmapped when the ontology has no
    concept for it, so proposing one anyway is an error too.
    """

    file: str
    column: str
    expected: tuple[str, str] | None
    found: tuple[str, str] | None
    needs_review: bool

    @property
    def correct(self) -> bool:
        """The proposal agrees with the reference."""
        return self.expected == self.found


def compare_columns(proposal: MappingProposal, reference: DatasetMapping) -> list[ColumnResult]:
    """Compare every column of the dataset, also those that should stay unmapped."""
    expected = column_meanings(reference)
    found = column_meanings(proposal.mapping)
    return [
        ColumnResult(
            c.file,
            c.column,
            expected.get((c.file, c.column)),
            found.get((c.file, c.column)),
            c.needs_review,
        )
        for c in proposal.columns
    ]
