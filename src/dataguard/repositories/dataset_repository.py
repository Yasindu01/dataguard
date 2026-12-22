"""Stores datasets. Design pattern: Repository."""

from datetime import UTC

from sqlalchemy import select

from dataguard.domain.dataset import Dataset, DatasetFile
from dataguard.repositories.database import SessionFactory
from dataguard.repositories.models import DatasetFileRow, DatasetRow


class DatasetRepository:
    """Reads and writes datasets, and returns them as domain objects."""

    def __init__(self, sessions: SessionFactory) -> None:
        """Keep the session factory."""
        self._sessions = sessions

    def add(self, dataset: Dataset) -> None:
        """Save a new dataset with its files."""
        row = DatasetRow(
            id=dataset.id,
            name=dataset.name,
            uploaded_at=dataset.uploaded_at,
            files=[
                DatasetFileRow(
                    position=position,
                    name=file.name,
                    row_count=file.row_count,
                    column_count=file.column_count,
                )
                for position, file in enumerate(dataset.files)
            ],
        )
        with self._sessions.begin() as session:
            session.add(row)

    def list_all(self) -> list[Dataset]:
        """Return all datasets, the newest first."""
        with self._sessions() as session:
            rows = session.scalars(select(DatasetRow).order_by(DatasetRow.uploaded_at.desc()))
            return [_to_dataset(row) for row in rows]

    def get(self, dataset_id: str) -> Dataset | None:
        """Return one dataset, or None when it does not exist."""
        with self._sessions() as session:
            row = session.get(DatasetRow, dataset_id)
            return None if row is None else _to_dataset(row)

    def delete(self, dataset_id: str) -> None:
        """Delete a dataset together with its files and mappings."""
        with self._sessions.begin() as session:
            row = session.get(DatasetRow, dataset_id)
            if row is not None:
                session.delete(row)


def _to_dataset(row: DatasetRow) -> Dataset:
    """Copy a database row to a domain object."""
    return Dataset(
        id=row.id,
        name=row.name,
        files=tuple(DatasetFile(f.name, f.row_count, f.column_count) for f in row.files),
        uploaded_at=row.uploaded_at.replace(tzinfo=UTC),  # SQLite does not store the time zone
    )
