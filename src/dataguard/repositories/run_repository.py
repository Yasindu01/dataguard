"""Stores assessment runs. Design pattern: Repository."""

from datetime import UTC, datetime

from sqlalchemy import select

from dataguard.domain.run import Run
from dataguard.repositories.database import SessionFactory
from dataguard.repositories.models import RunRow


class RunRepository:
    """Reads and writes runs, and returns them as domain objects."""

    def __init__(self, sessions: SessionFactory) -> None:
        """Keep the session factory."""
        self._sessions = sessions

    def add(self, run: Run) -> None:
        """Save a new run."""
        row = RunRow(id=run.id)
        self._copy(run, row)
        with self._sessions.begin() as session:
            session.add(row)

    def update(self, run: Run) -> None:
        """Save the current status and results of a run."""
        with self._sessions.begin() as session:
            self._copy(run, session.get_one(RunRow, run.id))

    def get(self, run_id: str) -> Run | None:
        """Return one run, or None when it does not exist."""
        with self._sessions() as session:
            row = session.get(RunRow, run_id)
            return None if row is None else _to_run(row)

    def list_all(self) -> list[Run]:
        """Return all runs, the newest first."""
        with self._sessions() as session:
            rows = session.scalars(select(RunRow).order_by(RunRow.created_at.desc()))
            return [_to_run(row) for row in rows]

    def delete(self, run_id: str) -> None:
        """Delete one run."""
        with self._sessions.begin() as session:
            row = session.get(RunRow, run_id)
            if row is not None:
                session.delete(row)

    @staticmethod
    def _copy(run: Run, row: RunRow) -> None:
        row.dataset_id = run.dataset_id
        row.mapping_version = run.mapping_version
        row.status = run.status
        row.created_at = run.created_at
        row.finished_at = run.finished_at
        row.error = run.error
        row.summary = run.summary
        row.dqv_turtle = run.dqv_turtle
        row.ontology_version = run.ontology_version
        row.created_by = run.created_by
        row.explanation = run.explanation


def _to_run(row: RunRow) -> Run:
    """Copy a database row to a domain object. SQLite does not store the time zone."""
    return Run(
        id=row.id,
        dataset_id=row.dataset_id,
        mapping_version=row.mapping_version,
        created_at=row.created_at.replace(tzinfo=UTC),
        status=row.status,
        finished_at=_utc(row.finished_at),
        error=row.error,
        summary=row.summary,
        dqv_turtle=row.dqv_turtle,
        ontology_version=row.ontology_version,
        created_by=row.created_by,
        explanation=row.explanation,
    )


def _utc(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)
