import pytest
from rdflib import XSD, URIRef

from dataguard.services.matching.candidates import Concept
from dataguard.services.matching.columns import ColumnProfile
from dataguard.services.matching.filters import (
    ValueLink,
    check_range,
    check_structure,
    find_keys,
    find_links,
    find_value_links,
    orient_links,
)
from dataguard.services.matching.ontology_terms import DataProperty, OntologyTerms
from dataguard.services.namespaces import DG, SCHEMA


def column(name, values, file="a.csv") -> ColumnProfile:
    return ColumnProfile(file, name, tuple(values), tuple(values))


def prop(range_iri) -> DataProperty:
    return DataProperty(URIRef("urn:p"), "p", (), "", frozenset(), range_iri, False)


@pytest.fixture(scope="module")
def terms(ontology_service) -> OntologyTerms:
    return OntologyTerms(ontology_service.graph)


def test_dates_fit_a_date_property_even_with_a_few_bad_values():
    values = ["2025-03-02T10:00:00"] * 9 + ["yesterday"]

    result = check_range(column("d", values), prop(XSD.dateTime), threshold=0.8)

    assert result.check.passed
    assert result.value_type == "dateTime"
    assert "90%" in result.check.detail


def test_prices_do_not_fit_a_date_property():
    result = check_range(column("p", ["18.75", "0.00"]), prop(XSD.dateTime), threshold=0.8)

    assert not result.check.passed


def test_whole_numbers_get_the_integer_type_for_a_decimal_range():
    assert check_range(column("q", ["1", "-2"]), prop(XSD.decimal), 0.8).value_type == "integer"
    assert check_range(column("p", ["1", "2.5"]), prop(XSD.decimal), 0.8).value_type == "decimal"


def test_a_text_property_accepts_numbers_but_not_dates_or_booleans():
    assert check_range(column("id", ["2001", "2002"]), prop(XSD.string), 0.8).check.passed
    assert not check_range(column("d", ["2025-03-02T10:00:00"]), prop(None), 0.8).check.passed
    assert not check_range(column("r", ["true", "false"]), prop(XSD.string), 0.8).check.passed


def test_an_empty_column_passes():
    assert check_range(column("e", []), prop(XSD.dateTime), 0.8).check.passed


def test_structure_accepts_the_main_class_and_classes_linked_to_it(terms):
    delivered = next(p for p in terms.properties if p.iri == DG.deliveredDate)
    relation = terms.relations_between(SCHEMA.Order, SCHEMA.ParcelDelivery)[0]
    concept = Concept(delivered, SCHEMA.ParcelDelivery, relation)

    assert check_structure(concept, SCHEMA.Order, terms).passed
    failed = check_structure(concept, SCHEMA.OrderItem, terms)
    assert not failed.passed
    assert "main class is order item" in failed.detail


def test_keys_are_columns_of_almost_unique_values():
    columns = [column("id", ["1", "2", "3", "3"]), column("all", ["1", "2", "3"])]

    assert [c.name for c in find_keys(columns, threshold=0.9)] == ["all"]
    assert [c.name for c in find_keys(columns, threshold=0.7)] == ["id", "all"]


def test_value_links_need_the_values_in_a_key_of_another_file():
    key = column("ord_id", ["1", "2", "3"], file="orders.csv")
    pointing = column("ord_id", ["1", "1", "3"], file="items.csv")
    other = column("ln", ["1", "9", "8"], file="items.csv")
    same_file = column("copy", ["1", "2"], file="orders.csv")

    links = find_value_links([pointing, other, same_file], [key], threshold=0.9)

    assert [(link.column.name, link.share) for link in links] == [("ord_id", 1.0)]


def test_link_property_comes_from_an_ontology_relation(terms):
    key = column("ord_id", ["1"], file="orders.csv")
    pointing = column("ord_id", ["1"], file="items.csv")
    value_link = ValueLink(pointing, key, 1.0)

    links = find_links(
        [value_link], {"orders.csv": SCHEMA.Order, "items.csv": SCHEMA.OrderItem}, terms
    )

    assert len(links) == 1
    assert links[0].relation.iri == SCHEMA.orderedItem
    assert links[0].inverse  # the ontology says: order orderedItem item


def test_no_link_without_a_relation_between_the_classes(terms):
    value_link = ValueLink(column("x", ["1"], "b.csv"), column("k", ["1"], "a.csv"), 1.0)

    links = find_links(
        [value_link], {"a.csv": SCHEMA.PaymentMethod, "b.csv": SCHEMA.OrderStatus}, terms
    )

    assert links == []


def test_the_file_whose_values_repeat_points_to_the_file_where_they_are_unique():
    orders = column("order_id", ["1", "2", "3", "4"], file="orders.csv")
    payments = column("order_id", ["1", "1", "2", "3", "4"], file="payments.csv")
    links = [ValueLink(payments, orders, 1.0), ValueLink(orders, payments, 1.0)]

    oriented = orient_links(links, unique_threshold=0.99)

    assert [(link.column.file, link.key.file, link.one_to_one) for link in oriented] == [
        ("payments.csv", "orders.csv", False)
    ]


def test_two_unique_columns_are_one_to_one_and_keep_both_directions():
    orders = column("customer_id", ["a", "b", "c"], file="orders.csv")
    customers = column("customer_id", ["c", "b", "a"], file="customers.csv")
    links = [ValueLink(orders, customers, 1.0), ValueLink(customers, orders, 1.0)]

    oriented = orient_links(links, unique_threshold=0.99)

    assert [link.one_to_one for link in oriented] == [True, True]


def test_no_link_points_to_a_column_that_itself_points_to_another_file():
    orders = column("order_id", ["1", "2", "3", "4"], file="orders.csv")
    payments = column("order_id", ["1", "1", "2", "3", "4"], file="payments.csv")
    items = column("order_id", ["1", "1", "1", "2", "4"], file="items.csv")
    links = [
        ValueLink(payments, orders, 1.0),
        ValueLink(orders, payments, 1.0),
        ValueLink(items, orders, 1.0),
        ValueLink(items, payments, 1.0),
    ]

    oriented = orient_links(links, unique_threshold=0.99)

    assert sorted((link.column.file, link.key.file) for link in oriented) == [
        ("items.csv", "orders.csv"),
        ("payments.csv", "orders.csv"),
    ]


def test_a_one_to_one_link_starts_at_the_domain_of_the_relation_and_needs_a_review(terms):
    orders = column("customer_id", ["a", "b"], file="orders.csv")
    customers = column("customer_id", ["b", "a"], file="customers.csv")
    links = [ValueLink(orders, customers, 1.0, True), ValueLink(customers, orders, 1.0, True)]
    classes = {"orders.csv": SCHEMA.Order, "customers.csv": SCHEMA.Person}

    found = find_links(links, classes, terms)

    assert [(link.file, link.relation.iri, link.inverse) for link in found] == [
        ("orders.csv", SCHEMA.customer, False)
    ]
    assert "cannot tell from the data which file points to which" in found[0].review_reason
