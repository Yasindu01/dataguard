import pytest

from dataguard.services.constraints import ConstraintError
from dataguard.services.shacl_compiler import compile_shapes
from tests.unit.compilers.helpers import broken_by, turtle


def order_and_delivery(ordered: str, delivered: str) -> str:
    return f"""
    ex:order a schema:Order ; schema:orderDate {ordered} ; schema:orderDelivery ex:delivery .
    ex:delivery a schema:ParcelDelivery ; dg:deliveredDate {delivered} .
    """


@pytest.mark.parametrize(
    ("delivered", "is_valid"),
    [("2025-03-01T10:00:01", True), ("2025-03-01T10:00:00", True), ("2025-03-01T09:59:59", False)],
)
def test_delivery_date_around_the_order_date(ontology_service, delivered, is_valid):
    data = order_and_delivery('"2025-03-01T10:00:00"^^xsd:dateTime', f'"{delivered}"^^xsd:dateTime')

    assert broken_by(ontology_service.graph, "C7", data) == ([] if is_valid else ["delivery"])


@pytest.mark.parametrize("ordered", ['"yesterday"', '"2025-13-45T10:00:00"^^xsd:dateTime'])
def test_bad_order_date_is_left_to_the_datatype_constraint(ontology_service, ordered):
    data = order_and_delivery(ordered, '"2025-03-01T10:00:00"^^xsd:dateTime')

    assert broken_by(ontology_service.graph, "C7", data) == []


EXPECTED_AFTER_DELIVERED = """
    dg:C91 a dg:QualityConstraint ; rdfs:comment "Two dates of the same delivery." ;
        dg:onClass schema:ParcelDelivery ; dg:onProperty schema:expectedArrivalUntil ;
        dg:comparedWith dg:deliveredDate ; dg:constraintType dg:NotBefore ;
        dg:severity dg:Warning ; dg:measuresDimension dg:Consistency .
"""


def test_both_dates_can_belong_to_the_same_class(ontology_service):
    ontology = ontology_service.graph + turtle(EXPECTED_AFTER_DELIVERED)
    data = """
    ex:delivery a schema:ParcelDelivery ;
        schema:expectedArrivalUntil "2025-03-01T00:00:00"^^xsd:dateTime ;
        dg:deliveredDate "2025-03-02T00:00:00"^^xsd:dateTime .
    """

    assert broken_by(ontology, "C91", data) == ["delivery"]


def test_link_can_start_at_the_checked_class(ontology_service):
    """The same comparison as C7, but seen from the order."""
    ontology = ontology_service.graph + turtle("""
    dg:C92 a dg:QualityConstraint ; rdfs:comment "Ordered after it was delivered." ;
        dg:onClass schema:Order ; dg:onProperty schema:orderDate ;
        dg:comparedWith dg:deliveredDate ; dg:constraintType dg:NotBefore ;
        dg:severity dg:Warning ; dg:measuresDimension dg:Consistency .
    """)
    data = order_and_delivery(
        '"2025-03-01T00:00:00"^^xsd:dateTime', '"2025-03-02T00:00:00"^^xsd:dateTime'
    )

    assert broken_by(ontology, "C92", data) == ["order"]


def test_classes_without_a_link_are_an_error(ontology_service):
    ontology = ontology_service.graph + turtle("""
    dg:C93 a dg:QualityConstraint ; rdfs:comment "There is no link." ;
        dg:onClass schema:PaymentMethod ; dg:onProperty schema:name ;
        dg:comparedWith dg:deliveredDate ; dg:constraintType dg:NotBefore ;
        dg:severity dg:Warning ; dg:measuresDimension dg:Consistency .
    """)

    with pytest.raises(ConstraintError, match="Expected one link"):
        compile_shapes(ontology)
