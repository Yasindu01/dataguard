"""Uploaded datasets and their saved mappings."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from dataguard.domain.mapping import DatasetMapping


@dataclass(frozen=True)
class DatasetFile:
    """One CSV file of a dataset."""

    name: str
    row_count: int
    column_count: int


@dataclass(frozen=True)
class Dataset:
    """A group of CSV files that were uploaded together."""

    id: str
    name: str
    files: tuple[DatasetFile, ...]
    uploaded_at: datetime


PROPOSED = "proposed"
CONFIRMED = "confirmed"


@dataclass(frozen=True)
class MappingVersion:
    """One saved version of the mapping of a dataset. Versions start at 1.

    A ``proposed`` version was made by the column matching and is never used to check data.
    A ``confirmed`` version was saved by an Analyst. ``details`` keeps the reasons of a proposal.
    """

    dataset_id: str
    version: int
    mapping: DatasetMapping
    created_at: datetime
    status: str = CONFIRMED
    details: dict[str, Any] | None = None
