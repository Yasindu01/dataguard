import pandas as pd
from rdflib import RDF, Literal

from dataguard.domain.mapping import DatasetMapping, EntityMapping, FileMapping, PropertyMapping
from dataguard.domain.validation import UnresolvedLink
from dataguard.services.lifting import DATA_IRI, lift
from dataguard.services.namespaces import DG, SCHEMA
from tests.conftest import load_mapping, load_tables

ORDER = {
    "ord_id": "1",
    "ord_dt": "2025-03-01T10:00:00",
    "cust": "CU1",
    "stat": "delivered",
    "pay": "paypal",
    "exp_dlv": "2025-03-08T00:00:00",
    "dlv_dt": "2025-03-04T00:00:00",
}
ITEM = {
    "ord_id": "1",
    "ln": "1",
    "prod": "P1",
    "qty": "1",
    "prz": "5.40",
    "frt": "1.00",
    "curr": "EUR",
    "ret": "false",
}


def lift_rows(orders: list[dict], items: list[dict] | None = None):
    """Lift rows that differ from the example rows only in the given cells."""
    tables = {
        "orders_dirty.csv": pd.DataFrame([ORDER | row for row in orders]),
        "order_items_dirty.csv": pd.DataFrame([ITEM | row for row in items or [{}]]),
    }
    return lift(tables, load_mapping("mapping_synthetic.json"))


def test_empty_cells_give_no_triples():
    graph = lift_rows([{"ord_dt": "", "cust": ""}]).graph

    assert not list(graph.triples((None, SCHEMA.orderDate, None)))
    assert not list(graph.triples((None, SCHEMA.customer, None)))
    assert not list(graph.subjects(RDF.type, SCHEMA.Person))


def test_bad_date_is_kept_as_it_was_written():
    graph = lift_rows([{"ord_dt": "yesterday"}]).graph

    assert list(graph.objects(None, SCHEMA.orderDate)) == [Literal("yesterday")]


def test_rows_with_the_same_order_number_are_two_orders():
    graph = lift_rows([{}, {}]).graph

    orders = list(graph.subjects(RDF.type, SCHEMA.Order))
    assert len(orders) == 2
    assert {str(graph.value(order, SCHEMA.orderNumber)) for order in orders} == {"1"}


def test_item_is_linked_to_every_order_with_its_number():
    graph = lift_rows([{}, {}, {"ord_id": "2"}]).graph

    assert len(list(graph.triples((None, SCHEMA.orderedItem, None)))) == 3  # 2 orders, 1 product


def test_same_customer_number_is_one_customer():
    graph = lift_rows([{}, {"ord_id": "2"}, {"ord_id": "3", "cust": "CU2"}]).graph

    customers = list(graph.subjects(RDF.type, SCHEMA.Person))
    assert len(customers) == 2
    assert len(list(graph.triples((None, SCHEMA.customer, None)))) == 3


def test_source_file_and_row_are_recorded():
    graph = lift_rows([{}, {"ord_id": "2"}]).graph

    order = graph.value(predicate=SCHEMA.orderNumber, object=Literal("2"))
    delivery = graph.value(order, SCHEMA.orderDelivery)
    for node in (order, delivery):
        assert graph.value(node, DG.sourceFile) == Literal("orders_dirty.csv")
        assert graph.value(node, DG.sourceRow) == Literal(2)


def test_shared_entity_keeps_its_first_row():
    graph = lift_rows([{}, {}]).graph
    customer = graph.value(predicate=RDF.type, object=SCHEMA.Person)

    assert list(graph.objects(customer, DG.sourceRow)) == [Literal(1)]


def test_every_node_has_a_source():
    mapping = load_mapping("mapping_synthetic.json")
    graph = lift(load_tables(mapping), mapping).graph

    for node in set(graph.subjects(RDF.type)):
        assert graph.value(node, DG.sourceFile)
        assert graph.value(node, DG.sourceRow)


def test_cancelled_status_adds_a_class():
    graph = lift_rows([{}, {"stat": "cancelled"}]).graph

    cancelled = list(graph.subjects(RDF.type, DG.CancelledOrder))
    assert [graph.value(order, DG.sourceRow) for order in cancelled] == [Literal(2)]


def test_item_of_an_unknown_order_is_returned_as_unresolved():
    result = lift_rows([{}], [{}, {"ord_id": "99"}, {"ord_id": ""}])

    assert result.unresolved_links == [UnresolvedLink("order_items_dirty.csv", 2, "ord_id", "99")]


def test_blank_line_is_not_an_order_but_is_counted():
    blank = dict.fromkeys(ORDER, "")
    graph = lift_rows([{}, blank, {"ord_id": "3"}]).graph

    rows = {graph.value(order, DG.sourceRow) for order in graph.subjects(RDF.type, SCHEMA.Order)}
    assert rows == {Literal(1), Literal(3)}


def test_special_characters_in_names_and_keys_give_valid_iris():
    entity = EntityMapping(
        "product", "schema:Product", "my key", (PropertyMapping("my key", "schema:name"),)
    )
    mapping = DatasetMapping((FileMapping("my file.csv", (entity,)),))
    table = pd.DataFrame([{"my key": "a/b <c>"}])

    graph = lift({"my file.csv": table}, mapping).graph

    product = graph.value(predicate=RDF.type, object=SCHEMA.Product)
    assert str(product) == f"{DATA_IRI}/Product/a%2Fb%20%3Cc%3E"
    assert graph.value(product, SCHEMA.name) == Literal("a/b <c>")
