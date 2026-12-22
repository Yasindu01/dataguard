from tests.unit.compilers.helpers import broken_by


def test_order_without_date_is_reported(ontology_service):
    data = """
    ex:none a schema:Order .
    ex:one a schema:Order ; schema:orderDate "2025-01-01T00:00:00"^^xsd:dateTime .
    """

    assert broken_by(ontology_service.graph, "C1", data) == ["none"]


def test_subclass_of_order_is_checked_too(ontology_service):
    data = "ex:cancelled a dg:CancelledOrder ."

    assert broken_by(ontology_service.graph, "C2", data) == ["cancelled"]


def test_more_values_than_the_minimum_are_allowed(ontology_service):
    data = "ex:order a schema:Order ; schema:orderedItem ex:item1, ex:item2 ."

    assert broken_by(ontology_service.graph, "C3", data) == []
