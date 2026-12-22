import pytest
from rdflib import RDF, Graph

from dataguard.services.inference import infer, infer_classes
from dataguard.services.namespaces import DG, SCHEMA
from dataguard.services.reasoner import run_hermit
from tests.unit.compilers.helpers import turtle
from tests.unit.test_reasoner import EX, needs_java

ITEMS = """
ex:returned a schema:OrderItem ; dg:isReturn true .
ex:sold a schema:OrderItem ; dg:isReturn false .
ex:unknown a schema:OrderItem .
"""


def deliveries(graph: Graph) -> set:
    return set(graph.subjects(RDF.type, DG.DeliveryDelay))


def test_item_marked_as_return_becomes_a_return_item(ontology_service):
    data = turtle(ITEMS)

    infer(data, ontology_service)

    assert set(data.subjects(RDF.type, DG.ReturnItem)) == {EX.returned}


@needs_java
def test_owl_rl_and_hermit_find_the_same_returns(ontology_service):
    data = turtle(ITEMS)
    hermit = run_hermit(ontology_service.graph + data).inferred_types
    by_hermit = {iri for iri, classes in hermit.items() if str(DG.ReturnItem) in classes}

    by_owl_rl = {
        str(individual)
        for individual, class_iri in infer_classes(data, ontology_service.graph)
        if class_iri == DG.ReturnItem
    }

    assert by_owl_rl == by_hermit == {str(EX.returned)}


def test_bad_values_do_not_disturb_the_reasoning(ontology_service):
    data = turtle(
        ITEMS
        + """
    ex:bad a schema:OrderItem ; dg:isReturn "maybe" ; dg:unitPrice "abc" .
    """
    )

    infer(data, ontology_service)

    assert set(data.subjects(RDF.type, DG.ReturnItem)) == {EX.returned}
    assert (EX.bad, DG.isReturn, None) in data


@pytest.mark.parametrize(
    ("delivered", "is_late"),
    [
        ('"2025-03-01T10:00:01"^^xsd:dateTime', True),
        ('"2025-03-01T10:00:00"^^xsd:dateTime', False),
        ('"2025-03-01T09:59:59"^^xsd:dateTime', False),
        ('"2025-13-45T10:00:00"^^xsd:dateTime', False),
        ('"yesterday"', False),
    ],
)
def test_late_delivery_becomes_a_delivery_delay(ontology_service, delivered, is_late):
    data = turtle(f"""
    ex:delivery a schema:ParcelDelivery ; dg:deliveredDate {delivered} ;
        schema:expectedArrivalUntil "2025-03-01T10:00:00"^^xsd:dateTime .
    """)

    infer(data, ontology_service)

    assert deliveries(data) == ({EX.delivery} if is_late else set())


def test_nothing_is_added_without_a_reason(ontology_service):
    data = turtle("ex:order a schema:Order .")

    infer(data, ontology_service)

    assert set(data) == {(EX.order, RDF.type, SCHEMA.Order)}
