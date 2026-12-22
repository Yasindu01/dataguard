"""Reads CSV files without changing any value."""

import csv
from pathlib import Path

import pandas as pd


class InvalidCsvError(ValueError):
    """The file is not a readable CSV file."""


def read_csv(path: Path, name: str | None = None) -> pd.DataFrame:
    """Read every cell as the text that is in the file.

    The ``csv`` module is used instead of ``pandas.read_csv``, because pandas guesses types
    and silently drops cells when a row is longer than the header. Blank lines are kept as
    empty rows, so that row numbers stay correct.

    ``name`` is used in error messages when the file is stored under another name.
    """
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file, strict=True)
            header = next(reader, [])
            _check_header(header)
            rows = [_fit_to_header(row, number, header) for number, row in enumerate(reader, 1)]
    except (InvalidCsvError, UnicodeDecodeError, csv.Error) as error:
        raise InvalidCsvError(
            f"{name or path.name} is not a valid UTF-8 CSV file: {error}"
        ) from error
    return pd.DataFrame(rows, columns=header, dtype=str)


def _check_header(header: list[str]) -> None:
    """The first line must have names, and each name must be used once."""
    if not header or "" in header:
        raise InvalidCsvError("the first line must contain a name for every column")
    if len(set(header)) != len(header):
        raise InvalidCsvError("two columns have the same name")


def _fit_to_header(row: list[str], number: int, header: list[str]) -> list[str]:
    """Add empty cells to a short row. A long row is an error, because cells would be lost."""
    if len(row) > len(header):
        raise InvalidCsvError(f"row {number} has more cells than the header")
    return row + [""] * (len(header) - len(row))
