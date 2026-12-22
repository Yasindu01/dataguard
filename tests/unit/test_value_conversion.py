import pytest
from rdflib import XSD, Literal

from dataguard.domain.mapping import PropertyMapping
from dataguard.services.value_conversion import to_literal


def convert(text: str, type_: str, date_format: str | None = None) -> Literal:
    return to_literal(text, PropertyMapping("column", "schema:name", type_, date_format))


@pytest.mark.parametrize(
    ("text", "type_", "datatype"),
    [
        ("5.40", "decimal", XSD.decimal),
        ("-5", "decimal", XSD.decimal),
        ("007", "integer", XSD.integer),
        ("2025-03-01T10:00:00", "dateTime", XSD.dateTime),
        ("2025-03-01T10:00:00+01:00", "dateTime", XSD.dateTime),
        (" 5.40 ", "string", None),
    ],
)
def test_good_value_gets_its_type_and_keeps_its_text(text, type_, datatype):
    literal = convert(text, type_)

    assert str(literal) == text
    assert literal.datatype == datatype
    assert not literal.ill_typed


@pytest.mark.parametrize(
    ("text", "type_"),
    [
        ("yesterday", "dateTime"),
        ("2025-03-01", "dateTime"),
        ("12,50", "decimal"),
        ("1e3", "decimal"),
        ("2.0", "integer"),
        ("maybe", "boolean"),
    ],
)
def test_bad_value_stays_a_plain_string(text, type_):
    assert convert(text, type_) == Literal(text)


def test_impossible_date_keeps_its_text_and_is_ill_typed():
    literal = convert("2025-13-45T10:00:00", "dateTime")

    assert str(literal) == "2025-13-45T10:00:00"
    assert literal.datatype == XSD.dateTime
    assert literal.ill_typed


def test_date_with_a_space_is_written_in_the_xsd_form():
    assert str(convert("2025-03-01 10:00:00", "dateTime")) == "2025-03-01T10:00:00"


def test_date_format_of_the_mapping_is_used():
    assert str(convert("31/12/2025", "dateTime", "%d/%m/%Y")) == "2025-12-31T00:00:00"
    assert convert("12/31/2025", "dateTime", "%d/%m/%Y") == Literal("12/31/2025")


@pytest.mark.parametrize(("text", "value"), [("true", True), ("FALSE", False), ("1", True)])
def test_boolean(text, value):
    assert convert(text, "boolean") == Literal(value)
