import pytest

from tests.unit.compilers.helpers import broken_by


@pytest.mark.parametrize(
    ("currency", "is_valid"),
    [("EUR", True), ("EU", False), ("EURO", False), ("eur", False), ("€", False), (" EUR", False)],
)
def test_currency(ontology_service, currency, is_valid):
    data = f'ex:item a schema:OrderItem ; schema:priceCurrency "{currency}" .'

    assert broken_by(ontology_service.graph, "C9", data) == ([] if is_valid else ["item"])
