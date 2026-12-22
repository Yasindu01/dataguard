"""One file with one row per order line becomes orders with several items."""

import pandas as pd
import pytest
from rdflib import RDF, Literal

from dataguard.domain.mapping import mapping_from_dict
from dataguard.services.lifting import lift
from dataguard.services.namespaces import SCHEMA
from dataguard.services.validation import ValidationService

MAPPING = mapping_from_dict(
    {
        "files": [
            {
                "file": "lines.csv",
                "entities": [
                    {
                        "name": "order",
                        "target_class": "schema:Order",
                        "key_column": "invoice",
                        "properties": [
                            {"column": "invoice", "property": "schema:orderNumber"},
                            {"column": "date", "property": "schema:orderDate", "type": "dateTime"},
                        ],
                        "links": [
                            {"property": "schema:orderedItem", "entity": "item"},
                            {"property": "schema:customer", "entity": "customer"},
                        ],
                    },
                    {
                        "name": "item",
                        "target_class": "schema:OrderItem",
                        "properties": [
                            {
                                "column": "qty",
                                "property": "schema:orderQuantity",
                                "type": "integer",
                            }
                        ],
                    },
                    {
                        "name": "customer",
                        "target_class": "schema:Person",
                        "key_column": "customer",
                        "properties": [{"column": "customer", "property": "schema:identifier"}],
                    },
                ],
            }
        ]
    }
)


def table(*rows: tuple[str, str, str, str]) -> dict[str, pd.DataFrame]:
    return {"lines.csv": pd.DataFrame(rows, columns=["invoice", "date", "qty", "customer"])}


TWO_LINES = table(
    ("7", "2025-01-01 10:00:00", "2", "A"),
    ("7", "2025-01-01 10:00:00", "3", "A"),
    ("8", "2025-01-02 10:00:00", "1", "B"),
)


def test_rows_with_the_same_number_are_one_order_with_several_items():
    graph = lift(TWO_LINES, MAPPING).graph

    orders = set(graph.subjects(RDF.type, SCHEMA.Order))
    assert len(orders) == 2
    assert len(set(graph.subjects(RDF.type, SCHEMA.OrderItem))) == 3
    order = graph.value(predicate=SCHEMA.orderNumber, object=Literal("7"))
    assert len(list(graph.objects(order, SCHEMA.orderedItem))) == 2


def constraints_broken(ontology_service, tables) -> list[str]:
    violations = ValidationService(ontology_service).validate(tables, MAPPING).violations
    return [v.constraint_id for v in violations]


def test_a_correct_file_has_no_violation(ontology_service):
    assert constraints_broken(ontology_service, TWO_LINES) == []


@pytest.mark.parametrize(
    ("second_line", "constraint"),
    [
        (("7", "2025-01-09 10:00:00", "3", "A"), "C1"),  # two dates for one order
        (("7", "2025-01-01 10:00:00", "3", "B"), "C2"),  # two customers for one order
        (("7", "2025-01-01 10:00:00", "-3", "A"), "C6"),  # only this line is wrong
    ],
)
def test_lines_that_contradict_each_other_are_found(ontology_service, second_line, constraint):
    tables = table(("7", "2025-01-01 10:00:00", "2", "A"), second_line)

    assert constraints_broken(ontology_service, tables) == [constraint]
