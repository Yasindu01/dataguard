import pytest

from dataguard.adapters.llm.prompt_builder import (
    ColumnSample,
    OntologyTerm,
    build_prompt,
    mask_value,
    masked_samples,
)


@pytest.mark.parametrize(
    ("value", "masked"),
    [
        ("CU10", "aa99"),
        ("18.75", "99.99"),
        ("-3", "-9"),
        ("credit_card", "aaaaaa_aaaa"),
        ("Müller", "aaaaaa"),
        ("€", "€"),
        ("anna@example.com", "aaaa@aaaaaaa.aaa"),
    ],
)
def test_digits_and_letters_are_hidden_and_separators_stay(value, masked):
    assert mask_value(value) == masked


@pytest.mark.parametrize(
    ("value", "masked"),
    [
        ("2025-03-02T10:24:00", "9999-99-99T99:99:99"),
        ("2025-03-02 10:24", "9999-99-99 99:99"),
        ("02/03/2025", "99/99/9999"),
        ("2025-03-02T10:24:00Z", "9999-99-99T99:99:99Z"),
    ],
)
def test_dates_keep_their_format(value, masked):
    assert mask_value(value) == masked


def test_text_that_is_not_a_date_loses_its_letters():
    assert mask_value("yesterday") == "aaaaaaaaa"


def test_at_most_five_different_samples_without_empty_cells():
    values = ["", "A1", "B2", "C3", "D44", "E555", "F6666", "G77777"]

    samples = masked_samples(values)

    assert samples == ["a9", "a99", "a999", "a9999", "a99999"]


def test_values_with_the_same_shape_are_shown_once():
    assert masked_samples(["CU01", "CU02", "CU03"]) == ["aa99"]


def test_prompt_contains_only_names_terms_and_masked_samples():
    columns = [ColumnSample("cust", ["CU10", "CU11"] * 50)]
    terms = [OntologyTerm("t1", "customer", "The party that places the order.")]

    prompt = build_prompt("Match the columns.", columns, terms)

    assert prompt == {
        "task": "Match the columns.",
        "columns": [{"name": "cust", "masked_samples": ["aa99"]}],
        "ontology_terms": [
            {"key": "t1", "label": "customer", "comment": "The party that places the order."}
        ],
    }
    assert "CU10" not in str(prompt)
