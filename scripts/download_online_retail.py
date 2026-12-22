"""Downloads the UCI Online Retail dataset and converts it from Excel to CSV.

    pip install -e ".[evaluation]"
    python scripts/download_online_retail.py

The result is ``data/online_retail/online_retail.csv``. The folder ``data/`` is never committed.
Dataset: Chen, D. (2015). Online Retail. UCI Machine Learning Repository.
https://doi.org/10.24432/C5BW33 (licence CC BY 4.0).
"""

import csv
import sys
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

PAGE = "https://archive.ics.uci.edu/dataset/352/online+retail"
URL = "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
EXCEL_NAME = "Online Retail.xlsx"
EXPECTED_ROWS = 541_909
FOLDER = Path("data/online_retail")


def cell_text(value: object) -> str:
    """Write a cell as text: a date in ISO form, and a whole number without ``.0``."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def convert(excel_file: Path, csv_file: Path) -> int:
    """Write the first sheet as CSV. Return the number of rows after the header."""
    sheet = load_workbook(excel_file, read_only=True).worksheets[0]
    count = -1  # the header is not counted
    with csv_file.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        for row in sheet.iter_rows(values_only=True):
            writer.writerow([cell_text(value) for value in row])
            count += 1
    return count


def download(excel_file: Path) -> None:
    """Download the archive from the official page and unpack the Excel file."""
    archive = excel_file.with_name("online_retail.zip")
    request = urllib.request.Request(URL, headers={"User-Agent": "dataguard-evaluation"})
    with urllib.request.urlopen(request, timeout=60) as answer, archive.open("wb") as file:
        while block := answer.read(1 << 20):
            file.write(block)
    with zipfile.ZipFile(archive) as content:
        excel_file.write_bytes(content.read(EXCEL_NAME))


def main() -> int:
    """Return 0 when the CSV file has the expected number of rows."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    excel_file = FOLDER / EXCEL_NAME
    if not excel_file.exists():
        print(f"Downloading {URL}")
        try:
            download(excel_file)
        except (OSError, zipfile.BadZipFile, KeyError) as error:
            print(f"The download failed: {error}")
            print(f"Open {PAGE}, click Download, and put '{EXCEL_NAME}' in {FOLDER}.")
            print("Then run this script again: it only converts the file.")
            return 1
    print("Converting to CSV (about a minute)")
    rows = convert(excel_file, FOLDER / "online_retail.csv")
    print(f"{rows:,} rows, expected {EXPECTED_ROWS:,}")
    return 0 if rows == EXPECTED_ROWS else 1


if __name__ == "__main__":
    sys.exit(main())
