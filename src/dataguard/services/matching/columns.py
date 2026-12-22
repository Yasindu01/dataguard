"""Stage 1: the facts about each column that the other stages need."""

from dataclasses import dataclass

from dataguard.services.lifting import Tables
from dataguard.services.matching.ontology_terms import words

MAX_VALUES = 1000
"""Only the first values are checked: enough to judge a column, and fast on large files."""


@dataclass(frozen=True)
class ColumnProfile:
    """One column of one file.

    ``values`` holds the first non-empty values. ``all_values`` holds every non-empty value,
    for the key and link checks, which must look at the whole column.
    """

    file: str
    name: str
    values: tuple[str, ...]
    all_values: tuple[str, ...]

    @property
    def text(self) -> str:
        """The column name as words, for the embeddings: ``dlv_dt`` becomes ``dlv dt``."""
        return words(self.name)

    @property
    def distinct_share(self) -> float:
        """The share of values that are different from each other (1.0 for a perfect key)."""
        if not self.all_values:
            return 0.0
        return len(set(self.all_values)) / len(self.all_values)


def profile_columns(tables: Tables) -> list[ColumnProfile]:
    """Describe every column of every file, in the order of the files and their columns."""
    profiles = []
    for file, table in tables.items():
        for column in table.columns:
            values = tuple(str(value) for value in table[column] if value)
            profiles.append(ColumnProfile(file, str(column), values[:MAX_VALUES], values))
    return profiles
