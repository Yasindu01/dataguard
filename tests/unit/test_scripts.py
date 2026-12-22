"""The parts of the scripts that decide something. Nothing is downloaded here."""

from datetime import datetime

import pandas as pd
import pytest
from openpyxl import Workbook
from scripts.download_online_retail import cell_text, convert
from scripts.evaluate import load_reference, sample_orders, settings_for

from dataguard.services.mapping_check import check_mapping
from dataguard.services.matching.evaluation import column_meanings


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, ""),
        (17850.0, "17850"),
        (2.55, "2.55"),
        ("C536379", "C536379"),
        (datetime(2010, 12, 1, 8, 26), "2010-12-01 08:26:00"),
    ],
)
def test_excel_cells_are_written_as_text(value, text):
    assert cell_text(value) == text


def test_converting_counts_the_rows_without_the_header(tmp_path):
    book = Workbook()
    for row in (["InvoiceNo", "Description"], ["1", "a, b"], ["2", None]):
        book.active.append(row)
    book.save(tmp_path / "in.xlsx")

    assert convert(tmp_path / "in.xlsx", tmp_path / "out.csv") == 2
    assert (tmp_path / "out.csv").read_text(
        encoding="utf-8"
    ) == 'InvoiceNo,Description\n1,"a, b"\n2,\n'


def test_a_sample_keeps_everything_that_belongs_to_its_orders():
    numbers = [str(n) for n in range(10)]
    tables = {
        "olist_orders_dataset.csv": pd.DataFrame({"order_id": numbers, "customer_id": numbers}),
        "olist_order_items_dataset.csv": pd.DataFrame({"order_id": numbers * 2}),
        "olist_customers_dataset.csv": pd.DataFrame({"customer_id": numbers}),
        "olist_order_payments_dataset.csv": pd.DataFrame({"order_id": numbers}),
    }

    sample = sample_orders(tables, 3)

    chosen = set(sample["olist_orders_dataset.csv"]["order_id"])
    assert len(chosen) == 3
    assert len(sample["olist_order_items_dataset.csv"]) == 6
    assert set(sample["olist_customers_dataset.csv"]["customer_id"]) == chosen


@pytest.mark.parametrize("dataset", ["olist", "online_retail"])
def test_the_ground_truth_fits_the_ontology(ontology_service, dataset):
    reference = load_reference(dataset)
    columns: dict[str, list[str]] = {}
    for (file, column), _ in column_meanings(reference).items():
        columns.setdefault(file, []).append(column)

    check_mapping(reference, columns, ontology_service.graph)


def test_the_evaluation_reads_only_the_gemini_settings(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("GEMINI_API_KEY=k\nDASHSCOPE_API_KEY=other\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    settings = settings_for(True)

    assert (settings.gemini_api_key, settings.dashscope_api_key) == ("k", None)
    assert settings_for(False).llm_provider == "fake"
