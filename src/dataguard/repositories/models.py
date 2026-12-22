"""SQLAlchemy tables."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class of all tables."""


class DatasetRow(Base):
    """An uploaded dataset."""

    __tablename__ = "dataset"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    uploaded_at: Mapped[datetime]
    files: Mapped[list["DatasetFileRow"]] = relationship(
        cascade="all, delete-orphan", order_by="DatasetFileRow.position"
    )
    mappings: Mapped[list["MappingRow"]] = relationship(cascade="all, delete-orphan")
    runs: Mapped[list["RunRow"]] = relationship(cascade="all, delete-orphan")


class DatasetFileRow(Base):
    """One file of a dataset. ``position`` keeps the order of the upload."""

    __tablename__ = "dataset_file"

    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    row_count: Mapped[int]
    column_count: Mapped[int]


class MappingRow(Base):
    """One version of the mapping of a dataset."""

    __tablename__ = "mapping"
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.id"))
    version: Mapped[int]
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(default="confirmed")
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


class RunRow(Base):
    """One assessment run, with its summary (JSON) and its DQV measurements (Turtle)."""

    __tablename__ = "run"

    id: Mapped[str] = mapped_column(primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.id"))
    mapping_version: Mapped[int]
    status: Mapped[str]
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    dqv_turtle: Mapped[str | None] = mapped_column(Text)
    ontology_version: Mapped[str | None] = mapped_column(default=None)
    created_by: Mapped[str | None] = mapped_column(default=None)
    explanation: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


class OntologyChangeRow(Base):
    """A proposed ontology change, with its rounds as JSON."""

    __tablename__ = "ontology_change"

    id: Mapped[str] = mapped_column(primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str]
    created_by: Mapped[str]
    created_at: Mapped[datetime]
    status: Mapped[str]
    rounds: Mapped[list[Any]] = mapped_column(JSON)
    reasons: Mapped[list[Any]] = mapped_column(JSON)
    approved_by: Mapped[str | None]
    approved_at: Mapped[datetime | None]
    published_version: Mapped[int | None]


class OntologyVersionRow(Base):
    """A saved version of the ontology extension. Its Turtle is a file in the data folder."""

    __tablename__ = "ontology_version"

    number: Mapped[int] = mapped_column(primary_key=True)
    version_info: Mapped[str]
    author: Mapped[str]
    created_at: Mapped[datetime]
    message: Mapped[str] = mapped_column(Text)
    parent: Mapped[int | None]
    is_active: Mapped[bool]


class OntologyActivationRow(Base):
    """One event of the version history: which version became active, by whom and when."""

    __tablename__ = "ontology_activation"

    id: Mapped[int] = mapped_column(primary_key=True)
    version_number: Mapped[int] = mapped_column(ForeignKey("ontology_version.number"))
    activated_by: Mapped[str]
    activated_at: Mapped[datetime]
    message: Mapped[str] = mapped_column(Text)


class UserRow(Base):
    """A user. Only the bcrypt hash of the password is stored."""

    __tablename__ = "user"

    id: Mapped[str] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]
    is_active: Mapped[bool]
    created_at: Mapped[datetime]
