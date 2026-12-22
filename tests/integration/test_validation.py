"""End to end: CSV files and a mapping go in, violations come out."""

import json

import pytest

from dataguard.domain.mapping import MappingError
from dataguard.services.validation import ValidationService
from tests.conftest import FIXTURES_DIR, load_mapping, load_tables


@pytest.fixture(scope="module")
def service(ontology_service) -> ValidationService:
    return ValidationService(ontology_service)


def test_dirty_files_give_exactly_the_expected_violations(service):
    mapping = load_mapping("mapping_synthetic.json")
    path = FIXTURES_DIR / "expected_violations.json"
    expected = json.loads(path.read_text(encoding="utf-8"))["violations"]

    result = service.validate(load_tables(mapping), mapping)

    # Lists and not sets, so a violation that is reported twice would be found.
    found = sorted((v.source_file, v.source_row, v.constraint_id) for v in result.violations)
    assert found == sorted((v["file"], v["row"], v["constraint"]) for v in expected)
    assert result.unresolved_links == []


def test_clean_files_give_no_violations(service):
    mapping = load_mapping("mapping_synthetic_clean.json")

    result = service.validate(load_tables(mapping), mapping)

    assert result.violations == []
    assert result.unresolved_links == []


def test_violation_says_what_is_wrong_where_and_why(service):
    mapping = load_mapping("mapping_synthetic.json")

    result = service.validate(load_tables(mapping), mapping)

    late = next(v for v in result.violations if v.constraint_id == "C10")
    assert late.severity == "Warning"
    assert late.dimension == "Currentness"
    assert (late.source_file, late.source_row) == ("orders_dirty.csv", 5)
    assert late.value == "2025-03-15T23:59:00"
    assert "expectedArrivalUntil" in late.message


def test_mapping_is_checked_before_the_data_is_lifted(service):
    mapping = load_mapping("mapping_synthetic.json")

    with pytest.raises(MappingError, match="is not in the dataset"):
        service.validate({}, mapping)


def test_checking_leaves_the_data_graph_unchanged(ontology_service):
    service = ValidationService(ontology_service)
    mapping = load_mapping("mapping_synthetic.json")
    graph = service.lift(load_tables(mapping), mapping).graph
    before = set(graph)

    assert service.check(graph)
    assert set(graph) == before
