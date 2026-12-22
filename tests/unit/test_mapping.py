import copy
import json

import pytest

from dataguard.domain.mapping import MappingError, mapping_from_dict
from dataguard.services.mapping_check import check_mapping
from tests.conftest import FIXTURES_DIR, load_mapping, load_tables


@pytest.fixture
def data() -> dict:
    return json.loads((FIXTURES_DIR / "mapping_synthetic.json").read_text(encoding="utf-8"))


def check(data: dict, ontology_service) -> None:
    tables = load_tables(load_mapping("mapping_synthetic.json"))
    columns = {name: list(table.columns) for name, table in tables.items()}
    check_mapping(mapping_from_dict(data), columns, ontology_service.graph)


def test_mapping_survives_saving_and_loading(data):
    mapping = mapping_from_dict(data)

    assert mapping_from_dict(json.loads(json.dumps(mapping.to_dict()))) == mapping


def test_fixture_mapping_fits_the_files_and_the_ontology(data, ontology_service):
    check(data, ontology_service)


@pytest.mark.parametrize(
    "wrong",
    [
        {},
        {"files": "orders.csv"},
        {"files": ["orders.csv"]},
        {"files": [{"file": "a.csv"}]},
        {"files": [{"file": 5, "entities": []}]},
        {"files": [{"file": "a.csv", "entities": [{"name": "order"}]}]},
        {"files": [], "unknown": "x"},
        {
            "files": [
                {"file": "a.csv", "entities": [{"name": "o", "target_class": "c", "links": [1]}]}
            ]
        },
    ],
)
def test_wrong_form_is_refused(wrong):
    with pytest.raises(MappingError):
        mapping_from_dict(wrong)


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("file",), "other.csv", "file 'other.csv' is not in the dataset"),
        (("entities", 0, "properties", 0, "column"), "nope", "column 'nope'"),
        (("entities", 0, "properties", 0, "type"), "number", "unknown type 'number'"),
        (("entities", 0, "properties", 0, "property"), "schema:color", "not a DatatypeProperty"),
        (("entities", 0, "properties", 0, "property"), "schema:customer", "not a DatatypeProperty"),
        (("entities", 0, "target_class"), "schema:Car", "not a Class"),
        (("entities", 0, "target_class"), "foaf:Person", "Unknown prefix"),
        (("entities", 0, "target_class"), "Order", "Unknown prefix"),
        (("entities", 0, "links", 0, "entity"), "buyer", "entity 'buyer'"),
        (("entities", 1, "name"), "order", "two entities have the same name"),
    ],
)
def test_mapping_that_does_not_fit_is_refused(data, ontology_service, path, value, message):
    wrong = copy.deepcopy(data)
    target = wrong["files"][0]
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value

    with pytest.raises(MappingError, match=message):
        check(wrong, ontology_service)


def test_file_mapped_twice_is_refused(data, ontology_service):
    data["files"].append(data["files"][0])

    with pytest.raises(MappingError, match="mapped twice"):
        check(data, ontology_service)
