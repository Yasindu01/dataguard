"""The choices of a person, checked like every other match.

When the proposal is wrong or unsure, an Analyst chooses another concept for a column, or
leaves it unmapped. A choice only narrows the options of its column: the concept must still
pass the range and structure checks, and a single-valued property is still used once. A choice
that does not survive is refused with the reason, so a person cannot skip the symbolic part.
"""

from collections.abc import Iterable, Sequence
from dataclasses import replace

from dataguard.domain.matching import ColumnChoice
from dataguard.services.matching.assignment import Option
from dataguard.services.matching.candidates import Concept
from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.namespaces import short_name

CHOSEN_SCORE = 100.0
"""Higher than any neural score, so a valid choice always wins the assignment."""


class ChoiceRefusedError(ValueError):
    """A choice names something unknown, or a symbolic check does not allow it."""


class Choices:
    """The choices for one proposal, by file and column."""

    def __init__(self, choices: Iterable[ColumnChoice], columns: Sequence[ColumnProfile]) -> None:
        """Keep the choices, and refuse a choice for a column that does not exist."""
        self._by_column: dict[tuple[str, str], ColumnChoice] = {}
        known = {(column.file, column.name) for column in columns}
        for choice in choices:
            key = (choice.file, choice.column)
            if key not in known:
                raise ChoiceRefusedError(f"There is no column '{choice.column}' in {choice.file}")
            if key in self._by_column:
                raise ChoiceRefusedError(f"Column '{choice.column}' has two choices")
            self._by_column[key] = choice

    def all(self) -> tuple[ColumnChoice, ...]:
        """Every choice."""
        return tuple(self._by_column.values())

    def get(self, file: str, column: str) -> ColumnChoice | None:
        """The choice for one column, if there is one."""
        return self._by_column.get((file, column))

    def narrow(self, option: Option, file: str, column: str) -> Option | None:
        """Return the option, or ``None`` when the person chose something else."""
        choice = self.get(file, column)
        if choice is None:
            return option
        if isinstance(option.choice, Concept) and is_concept(choice, option.choice):
            return replace(option, score=CHOSEN_SCORE)
        return None


def is_concept(choice: ColumnChoice, concept: Concept) -> bool:
    """Tell whether the person chose exactly this concept."""
    return (
        choice.property == short_name(concept.data_property.iri)
        and choice.target_class == short_name(concept.target_class)
        and choice.via == (short_name(concept.via.iri) if concept.via else None)
    )
