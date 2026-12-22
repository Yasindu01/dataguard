"""Rules of the upload that are easier to test without HTTP."""

from io import BytesIO

import pytest

from dataguard.repositories.database import open_database
from dataguard.repositories.dataset_repository import DatasetRepository
from dataguard.repositories.mapping_repository import MappingRepository
from dataguard.services.dataset_service import (
    DatasetService,
    FileTooLargeError,
    InvalidUploadError,
    NotCsvError,
    Upload,
)

HEADER = b"id\n"


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "datasets"


@pytest.fixture
def service(tmp_path, data_dir, ontology_service) -> DatasetService:
    sessions = open_database(tmp_path / "test.db")
    return DatasetService(
        DatasetRepository(sessions),
        MappingRepository(sessions),
        ontology_service,
        data_dir,
        max_file_bytes=10,
    )


def upload(name: str, content: bytes = b"id\n1\n") -> Upload:
    return Upload(name, BytesIO(content))


def test_file_of_exactly_the_maximum_size_is_accepted(service):
    dataset = service.create("test", [upload("a.csv", HEADER + b"1234567")])

    assert dataset.files[0].row_count == 1


def test_file_one_byte_over_the_maximum_is_refused_and_nothing_is_kept(service, data_dir):
    with pytest.raises(FileTooLargeError, match="b.csv"):
        service.create("test", [upload("a.csv"), upload("b.csv", HEADER + b"12345678")])

    assert service.list_all() == []
    assert list(data_dir.iterdir()) == []


def test_name_with_a_path_cannot_leave_the_data_folder(service, data_dir, tmp_path):
    dataset = service.create("test", [upload("../../evil.csv")])

    assert [path.name for path in (data_dir / dataset.id).iterdir()] == ["0.csv"]
    assert not list(tmp_path.parent.glob("**/evil.csv"))
    assert list(service.load_tables(dataset.id)) == ["../../evil.csv"]


@pytest.mark.parametrize(
    ("names", "error"),
    [([], InvalidUploadError), (["a.csv", "a.csv"], InvalidUploadError), (["a.xlsx"], NotCsvError)],
)
def test_wrong_group_of_files_is_refused(service, names, error):
    with pytest.raises(error):
        service.create("test", [upload(name) for name in names])
