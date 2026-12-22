"""Stage 4: choose the best combination of matches for a whole file.

The problem: each column gets at most one concept, and some concepts can be given to only
one column (a functional property, or the key of a linked entity). Among all combinations
that respect this, take the one with the highest total score.

This is the assignment problem, solved by the Hungarian algorithm
(``scipy.optimize.linear_sum_assignment``). The table has one row per column and one column
per "slot". A slot is a concept that only one column can take. Every column also has its own
"unmapped" slot, so leaving a column unmapped is always possible.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

FORBIDDEN = -1_000_000.0
UNMAPPED_SCORE = 0.0


@dataclass(frozen=True)
class Option:
    """A possible match of the column at index ``column``.

    Two options with the same ``slot`` can never both be chosen. ``choice`` is what the
    option stands for (a concept or a link).
    """

    column: int
    slot: Hashable
    score: float
    choice: object


@dataclass(frozen=True)
class Assignment:
    """The chosen option of each column (``None`` when unmapped) and the total score."""

    chosen: dict[int, Option | None]
    total: float


def assign(column_count: int, options: Sequence[Option], min_score: float) -> Assignment:
    """Return the combination of options with the highest total score.

    Options under ``min_score`` are never chosen.
    """
    slots = list(dict.fromkeys(option.slot for option in options))
    slot_index = {slot: index for index, slot in enumerate(slots)}
    table = np.full((column_count, len(slots) + column_count), FORBIDDEN)
    by_cell: dict[tuple[int, int], Option] = {}
    chosen: dict[int, Option | None] = dict.fromkeys(range(column_count))
    for option in options:
        cell = (option.column, slot_index[option.slot])
        if option.score >= min_score and option.score > table[cell]:
            table[cell] = option.score
            by_cell[cell] = option
    for row in range(column_count):
        table[row, len(slots) + row] = UNMAPPED_SCORE

    rows, columns = linear_sum_assignment(table, maximize=True)
    total = 0.0
    for row, column in zip(rows, columns, strict=True):
        found = by_cell.get((int(row), int(column)))
        if found is not None:
            chosen[int(row)] = found
            total += found.score
    return Assignment(chosen, total)
