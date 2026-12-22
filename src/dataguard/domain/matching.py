"""The result of the column matching: a proposed mapping and the reasons for it."""

from dataclasses import dataclass

from dataguard.domain.mapping import DatasetMapping


@dataclass(frozen=True)
class Check:
    """The result of one symbolic check."""

    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class ScoredCandidate:
    """A concept that a column may stand for, with its scores and checks.

    Terms are written with a short prefix, for example ``schema:orderDate``.
    """

    property: str
    target_class: str
    via: str | None
    description: str
    embedding_score: float
    llm_score: float
    score: float
    checks: tuple[Check, ...]

    def passed(self) -> bool:
        """True when every symbolic check passed."""
        return all(check.passed for check in self.checks)


@dataclass(frozen=True)
class LinkChoice:
    """The column points to ``key_column`` of ``file`` through ``property``."""

    property: str
    file: str
    key_column: str
    inverse: bool
    share: float
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class ColumnProposal:
    """What was chosen for one column, and why.

    A column has a ``chosen`` concept, a ``link``, or neither (unmapped). ``alternatives``
    lists the other best candidates, with the check that removed them if there was one.
    ``review_reason`` says why a person must check the column, when the reason is not a low
    confidence.
    """

    file: str
    column: str
    chosen: ScoredCandidate | None
    link: LinkChoice | None
    confidence: float
    needs_review: bool
    alternatives: tuple[ScoredCandidate, ...]
    review_reason: str | None = None


@dataclass(frozen=True)
class FileProposal:
    """The main class chosen for a file, and its key columns."""

    file: str
    main_class: str | None
    key_columns: tuple[str, ...]


@dataclass(frozen=True)
class ValueClassSuggestion:
    """A value of a column that gives the entity a subclass of the file's main class.

    For example ``stat = cancelled`` gives ``dg:CancelledOrder``. It always needs review.
    """

    file: str
    column: str
    value: str
    target_class: str
    reason: str


@dataclass(frozen=True)
class ColumnChoice:
    """What a person decided for one column, instead of the proposed match.

    The concept is written like a candidate of the proposal. Without a ``property`` the
    column stays unmapped.
    """

    file: str
    column: str
    property: str | None = None
    target_class: str | None = None
    via: str | None = None


@dataclass(frozen=True)
class MappingProposal:
    """A proposed mapping. It is used only after an Analyst has confirmed it."""

    mapping: DatasetMapping
    files: tuple[FileProposal, ...]
    columns: tuple[ColumnProposal, ...]
    llm_notes: dict[str, str]
    value_classes: tuple[ValueClassSuggestion, ...] = ()
    choices: tuple[ColumnChoice, ...] = ()
