"""Stores the versions of the mappings. Design pattern: Repository."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from dataguard.domain.dataset import CONFIRMED, MappingVersion
from dataguard.domain.mapping import DatasetMapping, mapping_from_dict
from dataguard.repositories.database import SessionFactory
from dataguard.repositories.models import MappingRow


class MappingRepository:
    """Saves mappings. An old version is never changed."""

    def __init__(self, sessions: SessionFactory) -> None:
        """Keep the session factory."""
        self._sessions = sessions

    def add_version(
        self,
        dataset_id: str,
        mapping: DatasetMapping,
        status: str = CONFIRMED,
        details: dict[str, Any] | None = None,
    ) -> MappingVersion:
        """Save the mapping with the next version number."""
        latest = select(func.max(MappingRow.version)).where(MappingRow.dataset_id == dataset_id)
        with self._sessions.begin() as session:
            row = MappingRow(
                dataset_id=dataset_id,
                version=(session.scalar(latest) or 0) + 1,
                content=mapping.to_dict(),
                created_at=datetime.now(UTC),
                status=status,
                details=details,
            )
            session.add(row)
            return _to_mapping_version(row)

    def get_latest(self, dataset_id: str, status: str | None = None) -> MappingVersion | None:
        """Return the newest version, or None when nothing was saved.

        With ``status``, only versions with this status are considered.
        """
        query = select(MappingRow).where(MappingRow.dataset_id == dataset_id)
        if status is not None:
            query = query.where(MappingRow.status == status)
        query = query.order_by(MappingRow.version.desc()).limit(1)
        with self._sessions() as session:
            row = session.scalar(query)
            return None if row is None else _to_mapping_version(row)


def _to_mapping_version(row: MappingRow) -> MappingVersion:
    """Copy a database row to a domain object."""
    return MappingVersion(
        dataset_id=row.dataset_id,
        version=row.version,
        mapping=mapping_from_dict(row.content),
        created_at=row.created_at.replace(tzinfo=UTC),  # SQLite does not store the time zone
        status=row.status,
        details=row.details,
    )
