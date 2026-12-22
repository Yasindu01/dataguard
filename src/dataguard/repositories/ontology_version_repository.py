"""Stores the ontology versions and the history of activations. Design pattern: Repository.

The Turtle of each version is a file in ``versions_dir``; the database keeps the facts about
it. A saved version is never changed or deleted: a rollback is a new activation event.
"""

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select, update

from dataguard.domain.ontology_version import Activation, OntologyVersion
from dataguard.repositories.database import SessionFactory
from dataguard.repositories.models import OntologyActivationRow, OntologyVersionRow


class OntologyVersionRepository:
    """Reads and writes versions (rows and files) and activation events."""

    def __init__(self, sessions: SessionFactory, versions_dir: Path) -> None:
        """Keep the session factory and the folder of the Turtle files."""
        self._sessions = sessions
        self._dir = versions_dir

    def add(
        self, turtle: str, version_info: str, author: str, message: str, parent: int | None
    ) -> OntologyVersion:
        """Save a new version with the next number. It is not active yet."""
        with self._sessions.begin() as session:
            number = (session.scalar(select(func.max(OntologyVersionRow.number))) or 0) + 1
            self._dir.mkdir(parents=True, exist_ok=True)
            self.path(number).write_text(turtle, encoding="utf-8", newline="\n")
            row = OntologyVersionRow(
                number=number,
                version_info=version_info,
                author=author,
                created_at=datetime.now(UTC),
                message=message,
                parent=parent,
                is_active=False,
            )
            session.add(row)
            return _to_version(row)

    def path(self, number: int) -> Path:
        """The Turtle file of a version."""
        return self._dir / f"v{number}.ttl"

    def read_turtle(self, number: int) -> str:
        """The Turtle text of a version."""
        return self.path(number).read_text(encoding="utf-8")

    def get(self, number: int) -> OntologyVersion | None:
        """One version, or None when it does not exist."""
        with self._sessions() as session:
            row = session.get(OntologyVersionRow, number)
            return None if row is None else _to_version(row)

    def list_all(self) -> list[OntologyVersion]:
        """Every version, the newest first."""
        query = select(OntologyVersionRow).order_by(OntologyVersionRow.number.desc())
        with self._sessions() as session:
            return [_to_version(row) for row in session.scalars(query)]

    def active(self) -> OntologyVersion | None:
        """The active version, or None before the first version is saved."""
        query = select(OntologyVersionRow).where(OntologyVersionRow.is_active)
        with self._sessions() as session:
            row = session.scalar(query)
            return None if row is None else _to_version(row)

    def activate(self, number: int, user: str, message: str) -> None:
        """Make one version active and record the event in the history."""
        with self._sessions.begin() as session:
            session.execute(update(OntologyVersionRow).values(is_active=False))
            session.get_one(OntologyVersionRow, number).is_active = True
            session.add(
                OntologyActivationRow(
                    version_number=number,
                    activated_by=user,
                    activated_at=datetime.now(UTC),
                    message=message,
                )
            )

    def history(self) -> list[Activation]:
        """Every activation event, the newest first."""
        query = select(OntologyActivationRow).order_by(OntologyActivationRow.id.desc())
        with self._sessions() as session:
            return [
                Activation(
                    row.version_number,
                    row.activated_by,
                    row.activated_at.replace(tzinfo=UTC),
                    row.message,
                )
                for row in session.scalars(query)
            ]


def _to_version(row: OntologyVersionRow) -> OntologyVersion:
    """Copy a database row to a domain object. SQLite does not store the time zone."""
    return OntologyVersion(
        number=row.number,
        version_info=row.version_info,
        author=row.author,
        created_at=row.created_at.replace(tzinfo=UTC),
        message=row.message,
        parent=row.parent,
        is_active=row.is_active,
    )
