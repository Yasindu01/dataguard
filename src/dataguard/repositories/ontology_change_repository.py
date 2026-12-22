"""Stores proposed ontology changes. Design pattern: Repository."""

from datetime import UTC, datetime

from sqlalchemy import select

from dataguard.domain.ontology_change import OntologyChange, rounds_from_json, rounds_to_json
from dataguard.repositories.database import SessionFactory
from dataguard.repositories.models import OntologyChangeRow


class OntologyChangeRepository:
    """Reads and writes ontology changes, and returns them as domain objects."""

    def __init__(self, sessions: SessionFactory) -> None:
        """Keep the session factory."""
        self._sessions = sessions

    def save(self, change: OntologyChange) -> None:
        """Insert a new change or update an existing one."""
        with self._sessions.begin() as session:
            row = session.get(OntologyChangeRow, change.id)
            if row is None:
                row = OntologyChangeRow(id=change.id)
                _copy(change, row)
                session.add(row)
            else:
                _copy(change, row)

    def get(self, change_id: str) -> OntologyChange | None:
        """Return one change, or None when it does not exist."""
        with self._sessions() as session:
            row = session.get(OntologyChangeRow, change_id)
            return None if row is None else _to_change(row)

    def list_all(self) -> list[OntologyChange]:
        """Return all changes, the newest first."""
        query = select(OntologyChangeRow).order_by(OntologyChangeRow.created_at.desc())
        with self._sessions() as session:
            return [_to_change(row) for row in session.scalars(query)]


def _copy(change: OntologyChange, row: OntologyChangeRow) -> None:
    row.question = change.question
    row.note = change.note
    row.trigger = change.trigger
    row.created_by = change.created_by
    row.created_at = change.created_at
    row.status = change.status
    row.rounds = rounds_to_json(change.rounds)
    row.reasons = list(change.reasons)
    row.approved_by = change.approved_by
    row.approved_at = change.approved_at
    row.published_version = change.published_version


def _to_change(row: OntologyChangeRow) -> OntologyChange:
    """Copy a database row to a domain object. SQLite does not store the time zone."""
    return OntologyChange(
        id=row.id,
        question=row.question,
        note=row.note,
        trigger=row.trigger,
        created_by=row.created_by,
        created_at=row.created_at.replace(tzinfo=UTC),
        status=row.status,
        rounds=rounds_from_json(row.rounds),
        reasons=list(row.reasons),
        approved_by=row.approved_by,
        approved_at=_utc(row.approved_at),
        published_version=row.published_version,
    )


def _utc(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)
