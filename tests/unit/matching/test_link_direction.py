"""Files with the shape of the Olist dataset: orders, customers, items and payments.

Every order has its own customer number (one-to-one), most orders have one payment and some
have several items. A key column must either be right or be marked for review: never wrong
with full confidence.
"""

import pandas as pd
import pytest

from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.adapters.llm.fake import FakeLLM
from dataguard.config import MatchingConfig
from dataguard.services.matching.service import MatchingService

ORDERS = 40


def olist_shaped_tables() -> dict[str, pd.DataFrame]:
    numbers = range(1, ORDERS + 1)
    orders = pd.DataFrame(
        {
            "order_id": [f"ord{n:03}" for n in numbers],
            "customer_id": [f"cus{n:03}" for n in numbers],
            "order_status": ["delivered"] * (ORDERS - 2) + ["canceled"] * 2,
            "order_purchase_timestamp": [f"2018-01-{n % 28 + 1:02} 10:00:00" for n in numbers],
            "order_estimated_delivery_date": [f"2018-02-{n % 28 + 1:02} 00:00:00" for n in numbers],
        }
    )
    customers = pd.DataFrame(
        {
            "customer_id": [f"cus{n:03}" for n in reversed(numbers)],
            "customer_unique_id": [f"person{n % 35:03}" for n in numbers],
            "customer_city": ["sao paulo", "rio de janeiro", "curitiba", "recife"] * (ORDERS // 4),
        }
    )
    item_orders = [f"ord{n:03}" for n in numbers] + [f"ord{n:03}" for n in range(1, 21)]
    items = pd.DataFrame(
        {
            "order_id": item_orders,
            "order_item_id": ["1"] * ORDERS + ["2"] * 20,
            "product_id": [f"prod{n % 13:03}" for n in range(len(item_orders))],
            "price": [f"{10 + n % 7}.90" for n in range(len(item_orders))],
        }
    )
    payment_orders = [f"ord{n:03}" for n in numbers] + ["ord001"]
    payments = pd.DataFrame(
        {
            "order_id": payment_orders,
            "payment_type": ["credit_card", "boleto", "voucher"] * 13 + ["credit_card"] * 2,
            "payment_value": [f"{20 + n % 11}.50" for n in range(len(payment_orders))],
        }
    )
    return {
        "orders.csv": orders,
        "order_items.csv": items,
        "customers.csv": customers,
        "order_payments.csv": payments,
    }


@pytest.fixture(scope="module")
def proposal(ontology_service):
    service = MatchingService(ontology_service, TfidfEmbeddings(), FakeLLM(), MatchingConfig())
    return service.propose(olist_shaped_tables())


def column(proposal, file, name):
    return next(c for c in proposal.columns if c.file == file and c.column == name)


def meaning(proposal_column) -> tuple[str, ...] | None:
    if proposal_column.link is not None:
        link = proposal_column.link
        return ("link", link.property, link.file)
    if proposal_column.chosen is not None:
        return (proposal_column.chosen.target_class, proposal_column.chosen.property)
    return None


RIGHT = {
    ("orders.csv", "order_id"): ("schema:Order", "schema:orderNumber"),
    ("orders.csv", "customer_id"): ("link", "schema:customer", "customers.csv"),
    ("customers.csv", "customer_id"): ("schema:Person", "schema:identifier"),
    ("order_items.csv", "order_id"): ("link", "schema:orderedItem", "orders.csv"),
    ("order_payments.csv", "order_id"): ("link", "schema:paymentMethod", "orders.csv"),
}


@pytest.mark.parametrize(("file", "name"), sorted(RIGHT))
def test_a_key_column_is_right_or_marked_for_review(proposal, file, name):
    found = column(proposal, file, name)

    assert found.needs_review or meaning(found) == RIGHT[(file, name)]


@pytest.mark.parametrize(
    ("file", "name"), [("orders.csv", "customer_id"), ("customers.csv", "customer_id")]
)
def test_both_columns_of_the_one_to_one_link_need_a_review_with_the_reason(proposal, file, name):
    found = column(proposal, file, name)

    assert found.needs_review
    assert "orders.csv and customers.csv are one-to-one" in found.review_reason


def test_the_files_that_repeat_the_order_number_point_to_the_orders(proposal):
    for file in ("order_items.csv", "order_payments.csv"):
        link = column(proposal, file, "order_id").link
        assert link is not None
        assert link.file == "orders.csv"  # not to the other file that repeats the number


def test_every_link_with_a_review_mark_says_why(proposal):
    reviewed = [c for c in proposal.columns if c.link is not None and c.needs_review]

    assert reviewed
    assert all(c.review_reason for c in reviewed)
