"""Checks that the example files contain exactly the errors that are documented.

The rules are written here a second time, with plain pandas, on purpose: the expected
results must not depend on the code that they will be used to test.
"""

import json

import pandas as pd

from tests.conftest import FIXTURES_DIR

CLEAN_TO_DIRTY_ORDERS = {
    "order_id": "ord_id",
    "order_date": "ord_dt",
    "customer_id": "cust",
    "order_status": "stat",
    "payment_method": "pay",
    "expected_delivery": "exp_dlv",
    "delivered_date": "dlv_dt",
}
CLEAN_TO_DIRTY_ITEMS = {
    "order_id": "ord_id",
    "line_number": "ln",
    "product_id": "prod",
    "quantity": "qty",
    "unit_price": "prz",
    "freight_value": "frt",
    "currency": "curr",
    "is_return": "ret",
}


def read_csv(file_name: str) -> pd.DataFrame:
    """Read everything as text, and number the rows from 1."""
    table = pd.read_csv(FIXTURES_DIR / file_name, dtype=str, keep_default_na=False)
    table.index = table.index + 1
    return table


def find_violations(orders: pd.DataFrame, items: pd.DataFrame) -> set[tuple[str, int, str]]:
    """Return (table, row, constraint) for every broken rule."""
    ordered = pd.to_datetime(orders["ord_dt"], format="ISO8601", errors="coerce")
    delivered = pd.to_datetime(orders["dlv_dt"], format="ISO8601", errors="coerce")
    expected = pd.to_datetime(orders["exp_dlv"], format="ISO8601", errors="coerce")
    price = pd.to_numeric(items["prz"])
    quantity = pd.to_numeric(items["qty"])

    broken_orders = {
        "C1": orders["ord_dt"] == "",
        "C2": orders["cust"] == "",
        "C3": ~orders["ord_id"].isin(items["ord_id"]),
        "C4": (orders["ord_dt"] != "") & ordered.isna(),
        "C7": delivered < ordered,
        "C8": orders["ord_id"].duplicated(keep=False),
        "C10": delivered > expected,
        "C11": (orders["dlv_dt"] != "") & delivered.isna(),
        "C12": (orders["exp_dlv"] != "") & expected.isna(),
    }
    broken_items = {
        "C5": price <= 0,
        "C6": (quantity < 1) & (items["ret"] != "true"),
        "C9": ~items["curr"].str.fullmatch("[A-Z]{3}"),
    }
    return {
        (table, row, constraint)
        for table, rules in (("orders", broken_orders), ("items", broken_items))
        for constraint, broken in rules.items()
        for row in broken[broken].index
    }


def read_expected_violations() -> set[tuple[str, int, str]]:
    path = FIXTURES_DIR / "expected_violations.json"
    tables = {"orders_dirty.csv": "orders", "order_items_dirty.csv": "items"}
    violations = json.loads(path.read_text(encoding="utf-8"))["violations"]
    return {(tables[v["file"]], v["row"], v["constraint"]) for v in violations}


def test_clean_files_have_no_errors():
    orders = read_csv("orders_clean.csv").rename(columns=CLEAN_TO_DIRTY_ORDERS)
    items = read_csv("order_items_clean.csv").rename(columns=CLEAN_TO_DIRTY_ITEMS)

    assert len(orders) == 20
    assert find_violations(orders, items) == set()


def test_dirty_files_have_exactly_the_expected_errors():
    found = find_violations(read_csv("orders_dirty.csv"), read_csv("order_items_dirty.csv"))

    assert found == read_expected_violations()


def test_every_constraint_has_a_planted_error():
    constraints = {constraint for _, _, constraint in read_expected_violations()}

    assert constraints == {f"C{number}" for number in range(1, 13)}


def test_every_item_belongs_to_an_order():
    for kind, key in (("clean", "order_id"), ("dirty", "ord_id")):
        orders, items = read_csv(f"orders_{kind}.csv"), read_csv(f"order_items_{kind}.csv")
        assert items[key].isin(orders[key]).all()
