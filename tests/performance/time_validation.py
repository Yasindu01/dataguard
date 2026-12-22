"""Measures the validation time on a generated dataset.

Run ``python -m tests.performance.time_validation 10000``. The name does not start with
``test_``, so pytest does not run it.
"""

import json
import random
import sys
import time
from datetime import datetime, timedelta

import pandas as pd

from dataguard.domain.mapping import mapping_from_dict
from dataguard.services.ontology_service import OntologyService
from dataguard.services.validation import ValidationService
from tests.conftest import FIXTURES_DIR, ONTOLOGY_DIR


def generate_tables(order_count: int) -> dict[str, pd.DataFrame]:
    """Create orders with one to three items. About 1 price in 100 is zero."""
    random.seed(1)
    orders, items = [], []
    for number in range(order_count):
        ordered = datetime(2025, 1, 1) + timedelta(minutes=13 * number)
        orders.append(
            {
                "ord_id": str(number),
                "ord_dt": ordered.isoformat(),
                "cust": f"CU{random.randrange(order_count // 3 + 1)}",
                "stat": "delivered",
                "pay": random.choice(["paypal", "credit_card"]),
                "exp_dlv": (ordered + timedelta(days=7)).isoformat(),
                "dlv_dt": (ordered + timedelta(days=random.randint(1, 8))).isoformat(),
            }
        )
        for line in range(random.randint(1, 3)):
            items.append(
                {
                    "ord_id": str(number),
                    "ln": str(line + 1),
                    "prod": f"P{random.randrange(500)}",
                    "qty": "1",
                    "prz": random.choice(["0.00"] + ["19.90"] * 99),
                    "frt": "4.90",
                    "curr": "EUR",
                    "ret": "false",
                }
            )
    return {"orders_dirty.csv": pd.DataFrame(orders), "order_items_dirty.csv": pd.DataFrame(items)}


def main() -> None:
    """Generate, validate and print the time."""
    tables = generate_tables(int(sys.argv[1]))
    mapping_file = FIXTURES_DIR / "mapping_synthetic.json"
    mapping = mapping_from_dict(json.loads(mapping_file.read_text(encoding="utf-8")))
    service = ValidationService(OntologyService(ONTOLOGY_DIR))

    start = time.perf_counter()
    result = service.validate(tables, mapping)
    seconds = time.perf_counter() - start

    row_count = sum(len(table) for table in tables.values())
    print(f"{row_count} rows, {len(result.violations)} violations, {seconds:.1f} seconds")


if __name__ == "__main__":
    main()
