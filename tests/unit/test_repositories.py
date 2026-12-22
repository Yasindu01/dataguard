from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, text

from dataguard.domain.dataset import Dataset, DatasetFile
from dataguard.domain.mapping import DatasetMapping
from dataguard.domain.ontology_change import (
    QUESTION_TRIGGER,
    VERIFIED,
    VERIFYING,
    CheckResult,
    OntologyChange,
    Proposal,
    Round,
)
from dataguard.domain.run import Run
from dataguard.repositories.database import open_database
from dataguard.repositories.dataset_repository import DatasetRepository
from dataguard.repositories.mapping_repository import MappingRepository
from dataguard.repositories.ontology_change_repository import OntologyChangeRepository
from dataguard.repositories.run_repository import RunRepository
from tests.conftest import load_mapping

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def dataset(id_: str, day: int = 1) -> Dataset:
    files = (DatasetFile("b.csv", 10, 3), DatasetFile("a.csv", 20, 4))
    return Dataset(id_, f"Dataset {id_}", files, datetime(2025, 1, day, tzinfo=UTC))


@pytest.fixture
def sessions(tmp_path):
    return open_database(tmp_path / "new folder" / "test.db")


def test_dataset_is_returned_as_it_was_saved(sessions):
    DatasetRepository(sessions).add(dataset("x"))

    assert DatasetRepository(sessions).get("x") == dataset("x")


def test_datasets_are_listed_newest_first(sessions):
    repository = DatasetRepository(sessions)
    for id_, day in (("old", 1), ("new", 3), ("middle", 2)):
        repository.add(dataset(id_, day))

    assert [item.id for item in repository.list_all()] == ["new", "middle", "old"]


def test_unknown_dataset(sessions):
    repository = DatasetRepository(sessions)

    assert repository.get("x") is None
    repository.delete("x")  # nothing happens


def test_each_dataset_has_its_own_mapping_versions(sessions):
    mappings = MappingRepository(sessions)
    for id_ in ("x", "y"):
        DatasetRepository(sessions).add(dataset(id_))
    first, second = (
        load_mapping("mapping_synthetic.json"),
        load_mapping("mapping_synthetic_clean.json"),
    )

    assert mappings.add_version("x", first).version == 1
    assert mappings.add_version("x", second).version == 2
    assert mappings.add_version("y", first).version == 1

    latest = mappings.get_latest("x")
    assert latest is not None
    assert (latest.version, latest.mapping) == (2, second)


def test_deleting_a_dataset_deletes_its_mappings(sessions):
    DatasetRepository(sessions).add(dataset("x"))
    MappingRepository(sessions).add_version("x", load_mapping("mapping_synthetic.json"))

    DatasetRepository(sessions).delete("x")

    assert DatasetRepository(sessions).list_all() == []
    assert MappingRepository(sessions).get_latest("x") is None


def test_data_is_still_there_after_opening_the_database_again(tmp_path):
    DatasetRepository(open_database(tmp_path / "test.db")).add(dataset("x"))

    assert DatasetRepository(open_database(tmp_path / "test.db")).get("x") is not None


def test_a_mapping_version_keeps_its_status_and_details(sessions):
    DatasetRepository(sessions).add(dataset("d1"))
    repository = MappingRepository(sessions)
    mapping = DatasetMapping(files=())

    repository.add_version("d1", mapping, "proposed", {"columns": []})
    repository.add_version("d1", mapping)
    repository.add_version("d1", mapping, "proposed")

    latest = repository.get_latest("d1")
    assert (latest.version, latest.status) == (3, "proposed")
    confirmed = repository.get_latest("d1", "confirmed")
    assert (confirmed.version, confirmed.status, confirmed.details) == (2, "confirmed", None)
    assert repository.get_latest("d1", "missing") is None


def test_an_older_database_gets_the_new_columns(tmp_path):
    path = tmp_path / "old.db"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE mapping (id INTEGER PRIMARY KEY, dataset_id VARCHAR, "
                "version INTEGER, content JSON, created_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO mapping VALUES (1, 'd1', 1, '{\"files\": []}', '2026-01-01 00:00:00')"
            )
        )
    engine.dispose()

    sessions = open_database(path)

    old = MappingRepository(sessions).get_latest("d1")
    assert (old.version, old.status, old.details) == (1, "confirmed", None)


def test_an_older_run_table_gets_the_ontology_version_and_the_author(tmp_path):
    path = tmp_path / "old.db"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE run (id VARCHAR PRIMARY KEY, dataset_id VARCHAR, "
                "mapping_version INTEGER, status VARCHAR, created_at DATETIME, "
                "finished_at DATETIME, error TEXT, summary JSON, dqv_turtle TEXT)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO run VALUES ('r1', 'd1', 1, 'created', '2026-01-01 00:00:00', "
                "NULL, NULL, NULL, NULL)"
            )
        )
    engine.dispose()

    old = RunRepository(open_database(path)).get("r1")

    assert (old.ontology_version, old.created_by) == (None, None)


def test_a_run_keeps_the_ontology_version_it_was_made_with(sessions):
    DatasetRepository(sessions).add(dataset("d1"))
    runs = RunRepository(sessions)
    runs.add(Run("r1", "d1", 1, NOW, ontology_version="0.6.0", created_by="ann"))

    saved = runs.get("r1")

    assert (saved.ontology_version, saved.created_by) == ("0.6.0", "ann")


def test_run_is_saved_updated_and_deleted_with_its_dataset(sessions):
    DatasetRepository(sessions).add(dataset("d1"))
    runs = RunRepository(sessions)
    run = Run("r1", "d1", 2, datetime(2026, 1, 1, tzinfo=UTC))
    runs.add(run)

    run.move_to("mapping")
    run.move_to("validating")
    run.complete({"overall_score": 0.5}, "turtle text", datetime(2026, 1, 2, tzinfo=UTC))
    runs.update(run)

    assert runs.get("r1") == run
    assert [r.id for r in runs.list_all()] == ["r1"]
    DatasetRepository(sessions).delete("d1")
    assert runs.get("r1") is None


def test_an_ontology_change_is_returned_as_it_was_saved(sessions):
    repository = OntologyChangeRepository(sessions)
    change = OntologyChange(
        "c1", "Which orders were paid by gift card?", "note", QUESTION_TRIGGER, "cora", NOW
    )
    repository.save(change)
    change.rounds = [Round(1, Proposal("t", "q", "p", "n", "r"), (CheckResult("syntax", True),))]
    change.move_to(VERIFYING)
    change.move_to(VERIFIED)
    change.approve("cora", NOW)
    repository.save(change)

    assert repository.get("c1") == change
    assert repository.get("other") is None
    assert repository.list_all() == [change]
