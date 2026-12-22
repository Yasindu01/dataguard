"""Uploads, lists and deletes datasets, and saves their mappings."""

import shutil
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO
from uuid import uuid4

from dataguard.domain.dataset import CONFIRMED, PROPOSED, Dataset, DatasetFile, MappingVersion
from dataguard.domain.mapping import mapping_from_dict
from dataguard.domain.matching import MappingProposal
from dataguard.repositories.dataset_repository import DatasetRepository
from dataguard.repositories.mapping_repository import MappingRepository
from dataguard.services.csv_reader import read_csv
from dataguard.services.lifting import Tables
from dataguard.services.mapping_check import check_mapping
from dataguard.services.ontology_service import OntologyService

CHUNK_SIZE = 1024 * 1024


class DatasetNotFoundError(LookupError):
    """There is no dataset with this id."""


class MappingNotFoundError(LookupError):
    """The dataset has no saved mapping."""


class MappingNotConfirmedError(LookupError):
    """The dataset has a proposed mapping, but no Analyst has confirmed a mapping yet."""


class NotCsvError(ValueError):
    """The name of the file does not end with ``.csv``."""


class InvalidUploadError(ValueError):
    """The files cannot be stored together as one dataset."""


class FileTooLargeError(ValueError):
    """The file is larger than the limit."""


@dataclass(frozen=True)
class Upload:
    """A file sent by the user."""

    name: str
    content: BinaryIO


class DatasetService:
    """Manages the uploaded files and the records about them.

    A file is stored as ``<data folder>/<dataset id>/<position>.csv``. The name given by the
    user is kept only in the database, so it can never point to a place outside the folder.
    """

    def __init__(
        self,
        datasets: DatasetRepository,
        mappings: MappingRepository,
        ontology: OntologyService,
        data_dir: Path,
        max_file_bytes: int,
    ) -> None:
        """Keep the repositories, the ontology and the limits."""
        self._datasets = datasets
        self._mappings = mappings
        self._ontology = ontology
        self._data_dir = data_dir
        self._max_file_bytes = max_file_bytes

    def create(self, name: str, uploads: Sequence[Upload]) -> Dataset:
        """Store the files. If one of them is refused, nothing is kept."""
        self._check_names([upload.name for upload in uploads])
        dataset_id = uuid4().hex
        folder = self._folder(dataset_id)
        folder.mkdir(parents=True)
        try:
            files = tuple(
                self._store(folder / f"{position}.csv", upload)
                for position, upload in enumerate(uploads)
            )
            dataset = Dataset(dataset_id, name, files, uploaded_at=datetime.now(UTC))
            self._datasets.add(dataset)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return dataset

    def list_all(self) -> list[Dataset]:
        """Return all datasets, the newest first."""
        return self._datasets.list_all()

    def get(self, dataset_id: str) -> Dataset:
        """Return one dataset."""
        dataset = self._datasets.get(dataset_id)
        if dataset is None:
            raise DatasetNotFoundError(f"There is no dataset '{dataset_id}'")
        return dataset

    def delete(self, dataset_id: str) -> None:
        """Delete the dataset, its mappings and its files."""
        dataset = self.get(dataset_id)
        self._datasets.delete(dataset.id)
        shutil.rmtree(self._folder(dataset.id), ignore_errors=True)

    def load_tables(self, dataset_id: str) -> Tables:
        """Read the files of a dataset. The keys are the names given by the user."""
        dataset = self.get(dataset_id)
        folder = self._folder(dataset.id)
        return {
            file.name: read_csv(folder / f"{position}.csv", file.name)
            for position, file in enumerate(dataset.files)
        }

    def save_mapping(self, dataset_id: str, data: dict[str, Any]) -> MappingVersion:
        """Check a mapping against the files and the ontology, then save it as confirmed.

        This is how an Analyst confirms a proposal: by saving it, changed or not.
        """
        tables = self.load_tables(dataset_id)
        mapping = mapping_from_dict(data)
        columns = {name: list(table.columns) for name, table in tables.items()}
        check_mapping(mapping, columns, self._ontology.graph)
        return self._mappings.add_version(dataset_id, mapping, CONFIRMED)

    def save_proposal(self, dataset_id: str, proposal: MappingProposal) -> MappingVersion:
        """Save a proposed mapping with its reasons. It is not used until it is confirmed."""
        dataset = self.get(dataset_id)
        details = asdict(proposal)
        del details["mapping"]
        return self._mappings.add_version(dataset.id, proposal.mapping, PROPOSED, details)

    def get_mapping(self, dataset_id: str) -> MappingVersion:
        """Return the newest mapping of a dataset, proposed or confirmed."""
        dataset = self.get(dataset_id)
        mapping = self._mappings.get_latest(dataset.id)
        if mapping is None:
            raise MappingNotFoundError(f"Dataset '{dataset_id}' has no mapping yet")
        return mapping

    def get_confirmed_mapping(self, dataset_id: str) -> MappingVersion:
        """Return the newest confirmed mapping: the only kind that may be used on the data."""
        dataset = self.get(dataset_id)
        mapping = self._mappings.get_latest(dataset.id, CONFIRMED)
        if mapping is None:
            if self._mappings.get_latest(dataset.id) is not None:
                raise MappingNotConfirmedError(
                    f"Dataset '{dataset_id}' has only a proposed mapping. Confirm it first with "
                    f"PUT /datasets/{dataset_id}/mapping."
                )
            raise MappingNotFoundError(f"Dataset '{dataset_id}' has no mapping yet")
        return mapping

    def _folder(self, dataset_id: str) -> Path:
        return self._data_dir / dataset_id

    def _check_names(self, names: list[str]) -> None:
        """Every file must be a CSV file with its own name."""
        if not names:
            raise InvalidUploadError("Send at least one CSV file")
        for name in names:
            if not name.lower().endswith(".csv"):
                raise NotCsvError(f"'{name}' is not a CSV file")
        if len(set(names)) != len(names):
            raise InvalidUploadError("Two files have the same name")

    def _store(self, path: Path, upload: Upload) -> DatasetFile:
        """Copy the file in small parts, stop at the size limit, and check that it is CSV."""
        size = 0
        with path.open("wb") as target:
            while chunk := upload.content.read(CHUNK_SIZE):
                size += len(chunk)
                if size > self._max_file_bytes:
                    limit = self._max_file_bytes // (1024 * 1024)
                    raise FileTooLargeError(f"'{upload.name}' is larger than {limit} MB")
                target.write(chunk)
        table = read_csv(path, upload.name)
        return DatasetFile(upload.name, row_count=len(table), column_count=len(table.columns))
