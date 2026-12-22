import pytest

from dataguard.services.matching.ontology_terms import OntologyTerms, words
from dataguard.services.namespaces import DG, SCHEMA


@pytest.fixture(scope="module")
def terms(ontology_service) -> OntologyTerms:
    return OntologyTerms(ontology_service.graph)


def test_entity_classes_come_from_the_disjoint_classes(terms):
    assert SCHEMA.Order in terms.entity_classes
    assert SCHEMA.ParcelDelivery in terms.entity_classes
    assert DG.QualityConstraint not in terms.entity_classes


def test_relations_are_derived_from_domains_and_ranges(terms):
    relations = {(r.source, r.iri, r.target) for r in terms.relations}

    assert (SCHEMA.Order, SCHEMA.orderDelivery, SCHEMA.ParcelDelivery) in relations
    assert (SCHEMA.Order, SCHEMA.orderedItem, SCHEMA.OrderItem) in relations
    assert (SCHEMA.OrderItem, SCHEMA.orderedItem, SCHEMA.Product) in relations
    assert [r.iri for r in terms.relations_between(SCHEMA.Order, SCHEMA.OrderItem)] == [
        SCHEMA.orderedItem
    ]


def test_properties_of_a_class_include_the_general_ones(terms):
    names = {prop.iri for prop in terms.properties_of(SCHEMA.ParcelDelivery)}

    assert DG.deliveredDate in names
    assert SCHEMA.identifier in names  # no domain: any class may use it
    assert SCHEMA.orderDate not in names
    assert DG.sourceRow not in names  # written by the lifting, never read from a column


def test_functional_properties_and_keys_are_read(terms):
    by_iri = {prop.iri: prop for prop in terms.properties}

    assert by_iri[SCHEMA.orderDate].functional
    assert not by_iri[SCHEMA.identifier].functional
    assert terms.keys[SCHEMA.Person] == {SCHEMA.identifier}
    assert SCHEMA.Order not in terms.keys


def test_alternative_labels_are_read(terms):
    assert "qty" in terms.alt_labels(SCHEMA.orderQuantity)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("orderDate", "order date"), ("dlv_dt", "dlv dt"), ("Order-ID", "order id")],
)
def test_names_are_split_into_words(name, expected):
    assert words(name) == expected
