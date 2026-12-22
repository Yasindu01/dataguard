"""Opens the SQLite database."""

from pathlib import Path

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from dataguard.repositories.models import Base

SessionFactory = sessionmaker[Session]


def open_database(path: Path) -> SessionFactory:
    """Create the file and the tables if they do not exist, and return a session factory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    _add_new_columns(engine)
    return sessionmaker(engine)


# Columns added after the first release, with the SQL that adds them to an older database.
NEW_COLUMNS = {
    (
        "mapping",
        "status",
    ): "ALTER TABLE mapping ADD COLUMN status VARCHAR NOT NULL DEFAULT 'confirmed'",
    ("mapping", "details"): "ALTER TABLE mapping ADD COLUMN details JSON",
    ("run", "ontology_version"): "ALTER TABLE run ADD COLUMN ontology_version VARCHAR",
    ("run", "created_by"): "ALTER TABLE run ADD COLUMN created_by VARCHAR",
    ("run", "explanation"): "ALTER TABLE run ADD COLUMN explanation JSON",
}


def _add_new_columns(engine: Engine) -> None:
    """Add the columns that a database created by an older version does not have yet.

    ``create_all`` creates missing tables but does not change existing ones. Mappings saved
    before the status existed were saved by a person, so they become ``confirmed``.
    """
    with engine.begin() as connection:
        for (table, column), statement in NEW_COLUMNS.items():
            existing = {c["name"] for c in inspect(connection).get_columns(table)}
            if column not in existing:
                connection.execute(text(statement))
