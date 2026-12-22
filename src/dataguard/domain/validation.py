"""Results of lifting and validation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class UnresolvedLink:
    """A foreign key value that exists in no row of the other file."""

    file: str
    row: int
    column: str
    value: str


@dataclass(frozen=True)
class Violation:
    """One broken constraint, with its place in the data."""

    constraint_id: str
    severity: str
    dimension: str
    focus_node: str
    source_file: str
    source_row: int
    value: str | None
    message: str


@dataclass(frozen=True)
class ValidationResult:
    """Everything that was found in a dataset."""

    violations: list[Violation]
    unresolved_links: list[UnresolvedLink]
