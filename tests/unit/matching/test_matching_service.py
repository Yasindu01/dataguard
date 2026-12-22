"""The column matching, end to end on the example files, with TF-IDF embeddings and a fake LLM."""

import json

import pandas as pd
import pytest

from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.adapters.llm.fake import FakeLLM
from dataguard.config import MatchingConfig
from dataguard.services.matching.evaluation import matching_accuracy
from dataguard.services.matching.service import MatchingService
from dataguard.services.validation import ValidationService
from tests.conftest import load_mapping, load_tables


def service(ontology_service, llm=None, **config) -> MatchingService:
    return MatchingService(
        ontology_service, TfidfEmbeddings(), llm or FakeLLM(), MatchingConfig(**config)
    )


def column(proposal, file, name):
    return next(c for c in proposal.columns if c.file == file and c.column == name)


@pytest.fixture(scope="module")
def clean(ontology_service):
    reference = load_mapping("mapping_synthetic_clean.json")
    tables = load_tables(reference)
    return reference, tables, service(ontology_service).propose(tables)


@pytest.fixture(scope="module")
def dirty(ontology_service):
    reference = load_mapping("mapping_synthetic.json")
    tables = load_tables(reference)
    return reference, tables, service(ontology_service).propose(tables)


def test_main_classes_and_the_link_between_the_files(clean):
    _, _, proposal = clean

    assert [(f.file, f.main_class) for f in proposal.files] == [
        ("orders_clean.csv", "schema:Order"),
        ("order_items_clean.csv", "schema:OrderItem"),
    ]
    link = column(proposal, "order_items_clean.csv", "order_id").link
    assert (link.property, link.file, link.key_column, link.inverse) == (
        "schema:orderedItem",
        "orders_clean.csv",
        "order_id",
        True,
    )


def test_delivery_columns_go_to_the_linked_delivery(clean):
    _, _, proposal = clean

    chosen = column(proposal, "orders_clean.csv", "delivered_date").chosen
    assert (chosen.property, chosen.target_class, chosen.via) == (
        "dg:deliveredDate",
        "schema:ParcelDelivery",
        "schema:orderDelivery",
    )
    assert all(check.passed for check in chosen.checks)


def test_a_linked_entity_with_a_key_uses_its_key_column(clean):
    _, _, proposal = clean

    entities = {e.name: e for e in proposal.mapping.files[0].entities}
    assert entities["order_status"].key_column == "order_status"
    assert entities["order_delivery"].key_column is None


def test_proposal_gives_the_same_violations_as_the_hand_written_mapping(
    ontology_service, clean, dirty
):
    validation = ValidationService(ontology_service)
    for reference, tables, proposal in (clean, dirty):
        found = validation.validate(tables, proposal.mapping).violations
        expected = validation.validate(tables, reference).violations
        assert [(v.source_file, v.source_row, v.constraint_id) for v in found] == [
            (v.source_file, v.source_row, v.constraint_id) for v in expected
        ]


def test_matching_accuracy_on_the_example_files(clean, dirty):
    clean_accuracy = matching_accuracy(clean[2].mapping, clean[0])
    dirty_accuracy = matching_accuracy(dirty[2].mapping, dirty[0])

    # Person and Organization can both be a customer, so the
    # ontology alone cannot choose; that column is marked "needs review".
    assert (clean_accuracy.correct, clean_accuracy.total) == (14, 15)
    assert (dirty_accuracy.correct, dirty_accuracy.total) == (13, 15)


def test_equal_candidates_are_sent_to_review(clean):
    _, _, proposal = clean

    customer = column(proposal, "orders_clean.csv", "customer_id")
    assert customer.chosen.property == "schema:identifier"
    assert customer.needs_review
    assert customer.alternatives[0].score == customer.chosen.score


def test_low_confidence_is_sent_to_review(dirty):
    _, _, proposal = dirty

    order_date = column(proposal, "orders_dirty.csv", "ord_dt")
    assert order_date.chosen.property == "schema:orderDate"
    assert order_date.confidence < 0.5
    assert order_date.needs_review
    assert not column(proposal, "order_items_dirty.csv", "qty").needs_review


def test_review_threshold_comes_from_the_settings(ontology_service):
    reference = load_mapping("mapping_synthetic_clean.json")

    proposal = service(ontology_service, review_threshold=1.01).propose(load_tables(reference))

    assert all(c.needs_review for c in proposal.columns)


def test_wrong_llm_guesses_are_corrected_by_the_ontology(ontology_service):
    """The LLM proposes, the ontology decides.

    The fake LLM is very sure that the price column holds a date and that the
    customer column holds a product identifier. Both guesses get the highest neural score,
    but the range check (prices are not dates) and the structure check (a product is not
    linked to an order) remove them.
    """

    def respond(prompt):
        parts = json.loads(prompt)
        keys = {t["label"]: t["key"] for t in parts["ontology_terms"]}
        if "prz" in [c["name"] for c in parts["columns"]]:
            date = next(k for label, k in keys.items() if label.startswith("expected arrival"))
            price = keys["unit price of order item"]
            return {
                "matches": [
                    {"column": "prz", "term": date, "confidence": 1.0},
                    {"column": "prz", "term": price, "confidence": 0.6},
                ]
            }
        product = next(k for label, k in keys.items() if "product, linked from order item" in label)
        return {"matches": [{"column": "cust", "term": product, "confidence": 1.0}]}

    reference = load_mapping("mapping_synthetic.json")
    llm = FakeLLM(respond=respond)

    proposal = service(ontology_service, llm).propose(load_tables(reference))

    price = column(proposal, "order_items_dirty.csv", "prz")
    assert price.chosen.property == "dg:unitPrice"
    rejected = next(a for a in price.alternatives if a.property == "schema:expectedArrivalUntil")
    assert rejected.llm_score == 1.0
    assert rejected.score > price.chosen.score  # the neural part preferred the wrong one
    assert not next(c for c in rejected.checks if c.name == "range").passed

    customer = column(proposal, "orders_dirty.csv", "cust")
    assert customer.chosen.target_class != "schema:Product"
    wrong = next(a for a in customer.alternatives if a.target_class == "schema:Product")
    assert wrong.llm_score == 1.0
    assert not wrong.passed()


def test_a_functional_property_is_used_by_one_column_only(dirty):
    _, _, proposal = dirty

    order_number = [
        c for c in proposal.columns if c.chosen and c.chosen.property == "schema:orderNumber"
    ]
    assert len(order_number) == 1


def test_a_column_that_fits_nothing_stays_unmapped_and_needs_review(dirty):
    _, _, proposal = dirty

    line = column(proposal, "order_items_dirty.csv", "ln")
    assert line.chosen is None and line.link is None
    assert line.needs_review


def test_a_functional_property_taken_by_another_column_is_explained_once(dirty):
    _, _, proposal = dirty

    expected = column(proposal, "orders_dirty.csv", "exp_dlv")
    delivered = next(a for a in expected.alternatives if a.property == "dg:deliveredDate")
    single = [c for c in delivered.checks if c.name == "single-valued"]
    assert [(c.passed, c.detail) for c in single] == [(False, "already chosen for column 'dlv_dt'")]
    assert expected.chosen.property == "schema:expectedArrivalUntil"


def test_a_status_value_is_suggested_as_a_value_class(dirty):
    reference, _, proposal = dirty

    [suggestion] = proposal.value_classes
    assert (suggestion.file, suggestion.column, suggestion.value, suggestion.target_class) == (
        "orders_dirty.csv",
        "stat",
        "cancelled",
        "dg:CancelledOrder",
    )
    assert "subclass of schema:Order" in suggestion.reason
    assert column(proposal, "orders_dirty.csv", "stat").needs_review
    main = proposal.mapping.files[0].entities[0]
    assert main.value_classes == reference.files[0].entities[0].value_classes


def order_lines(numbers: list[str], **extra: list[str]) -> dict[str, pd.DataFrame]:
    """One file whose rows have an order number and other columns."""
    dates = ["2025-01-01 10:00:00"] * len(numbers)
    return {"lines.csv": pd.DataFrame({"order_number": numbers, "order_date": dates, **extra})}


def order_key(ontology_service, tables) -> str | None:
    proposal = service(ontology_service).propose(tables)
    main = proposal.mapping.files[0].entities[0]
    assert main.target_class == "schema:Order"
    return main.key_column


def test_a_file_with_order_lines_groups_its_rows_by_order_number(ontology_service):
    tables = order_lines(["1", "1", "2", "2"], quantity=["1", "2", "3", "4"])

    assert order_key(ontology_service, tables) == "order_number"


def test_a_repeated_number_in_a_file_without_lines_stays_a_duplicate(ontology_service):
    tables = order_lines(["1", "1", "2", "2"], delivered_date=["2025-01-03 10:00:00"] * 4)

    assert order_key(ontology_service, tables) is None
