"""Turns the text of a CSV cell into an RDF literal.

The text is never corrected. If it does not fit the expected type it is kept as it was
written, so that the constraints can find it.
"""

import logging
import re
from collections.abc import Callable
from datetime import datetime

from rdflib import XSD, Literal

from dataguard.domain.mapping import PropertyMapping

# rdflib logs a long warning for every wrong date. Here wrong dates are expected.
logging.getLogger("rdflib.term").setLevel(logging.ERROR)

ISO_DATE_TIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?")
DECIMAL = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
INTEGER = re.compile(r"[+-]?\d+")
BOOLEANS = {"true": True, "1": True, "false": False, "0": False}


def to_literal(text: str, mapping: PropertyMapping) -> Literal:
    """Convert ``text`` to the type given in the mapping."""
    if mapping.type == "dateTime" and mapping.format:
        return _date_with_format(text, mapping.format)
    return _CONVERTERS[mapping.type](text)


def _string(text: str) -> Literal:
    return Literal(text)


def _date_time(text: str) -> Literal:
    """Convert an ISO date and time, written with ``T`` or a space in the middle.

    A text with the form of a date but an impossible value, such as month 13, keeps the
    type dateTime and its original text. Any other text stays a plain string. A date
    without a time also stays a string, because adding a time would be a guess.
    """
    if not ISO_DATE_TIME.fullmatch(text):
        return Literal(text)
    try:
        return Literal(datetime.fromisoformat(text).isoformat(), datatype=XSD.dateTime)
    except ValueError:
        return Literal(text, datatype=XSD.dateTime)


def _date_with_format(text: str, date_format: str) -> Literal:
    """Convert a date with the format that the mapping gives."""
    try:
        value = datetime.strptime(text, date_format)
    except ValueError:
        return Literal(text)
    return Literal(value.isoformat(), datatype=XSD.dateTime)


def _decimal(text: str) -> Literal:
    if not DECIMAL.fullmatch(text):
        return Literal(text)
    return Literal(text, datatype=XSD.decimal, normalize=False)


def _integer(text: str) -> Literal:
    if not INTEGER.fullmatch(text):
        return Literal(text)
    return Literal(text, datatype=XSD.integer, normalize=False)


def _boolean(text: str) -> Literal:
    value = BOOLEANS.get(text.lower())
    return Literal(text) if value is None else Literal(value)


_CONVERTERS: dict[str, Callable[[str], Literal]] = {
    "string": _string,
    "dateTime": _date_time,
    "decimal": _decimal,
    "integer": _integer,
    "boolean": _boolean,
}
