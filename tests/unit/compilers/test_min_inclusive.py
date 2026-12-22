import pytest

from tests.unit.compilers.helpers import broken_by


@pytest.mark.parametrize(("quantity", "is_valid"), [(2, True), (1, True), (0, False), (-2, False)])
def test_quantity_of_a_normal_item(ontology_service, quantity, is_valid):
    data = f"ex:item a schema:OrderItem ; schema:orderQuantity {quantity} ."

    assert broken_by(ontology_service.graph, "C6", data) == ([] if is_valid else ["item"])


@pytest.mark.parametrize("quantity", [1, 0, -2])
def test_return_is_never_reported(ontology_service, quantity):
    data = f"ex:item a schema:OrderItem, dg:ReturnItem ; schema:orderQuantity {quantity} ."

    assert broken_by(ontology_service.graph, "C6", data) == []
