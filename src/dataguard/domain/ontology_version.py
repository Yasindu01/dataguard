"""Saved versions of the DataGuard ontology extension."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class OntologyVersion:
    """One saved version of ``dataguard.ttl``.

    ``number`` counts the saved versions (1, 2, 3 …); ``version_info`` is the
    ``owl:versionInfo`` written in the file (for example ``0.5.1``). ``parent`` is the version
    that was active when this one was made.
    """

    number: int
    version_info: str
    author: str
    created_at: datetime
    message: str
    parent: int | None
    is_active: bool


@dataclass(frozen=True)
class Activation:
    """One event of the history: a version became the active one."""

    version_number: int
    activated_by: str
    activated_at: datetime
    message: str


@dataclass(frozen=True)
class TermDiff:
    """The triples added and removed about one term, written in Turtle-like lines."""

    term: str
    added: tuple[str, ...]
    removed: tuple[str, ...]


@dataclass(frozen=True)
class VersionDiff:
    """The difference between two versions, grouped by term."""

    from_version: int
    to_version: int
    terms: tuple[TermDiff, ...]
