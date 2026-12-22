from tests.unit.compilers.helpers import broken_by


def test_every_delay_is_reported_with_or_without_a_date(ontology_service):
    data = """
    ex:late a dg:DeliveryDelay ; dg:deliveredDate "2025-03-01T00:00:00"^^xsd:dateTime .
    ex:lateWithoutDate a dg:DeliveryDelay .
    ex:onTime a schema:ParcelDelivery .
    """

    assert broken_by(ontology_service.graph, "C10", data) == ["late", "lateWithoutDate"]


def test_individual_with_two_types_is_reported_once(ontology_service):
    data = "ex:late a dg:DeliveryDelay, schema:ParcelDelivery ."

    assert broken_by(ontology_service.graph, "C10", data) == ["late"]
