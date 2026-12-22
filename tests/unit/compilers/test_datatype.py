import pytest

from tests.unit.compilers.helpers import broken_by


@pytest.mark.parametrize(
    ("date", "is_valid"),
    [
        ('"2025-12-31T23:59:59"^^xsd:dateTime', True),
        ('"2025-13-01T00:00:00"^^xsd:dateTime', False),
        ('"2025-12-31T23:59:59"', False),
        ('"yesterday"', False),
    ],
)
def test_order_date(ontology_service, date, is_valid):
    data = f"ex:order a schema:Order ; schema:orderDate {date} ."

    assert broken_by(ontology_service.graph, "C4", data) == ([] if is_valid else ["order"])


def test_missing_date_is_not_a_datatype_error(ontology_service):
    assert broken_by(ontology_service.graph, "C4", "ex:order a schema:Order .") == []
