import pytest

from tests.unit.compilers.helpers import broken_by


@pytest.mark.parametrize(
    ("price", "is_valid"),
    [("0.01", True), ("100", True), ("0", False), ("0.00", False), ("-1", False)],
)
def test_unit_price(ontology_service, price, is_valid):
    data = f"ex:item a schema:OrderItem ; dg:unitPrice {price} ."

    assert broken_by(ontology_service.graph, "C5", data) == ([] if is_valid else ["item"])


def test_price_that_is_not_a_number_is_reported(ontology_service):
    data = 'ex:item a schema:OrderItem ; dg:unitPrice "12,50" .'

    assert broken_by(ontology_service.graph, "C5", data) == ["item"]
