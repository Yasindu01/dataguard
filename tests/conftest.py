"""Shared paths and fixtures."""

import json
from pathlib import Path

import pandas as pd
import pytest

from dataguard.domain.mapping import DatasetMapping, mapping_from_dict
from dataguard.services.csv_reader import read_csv
from dataguard.services.ontology_service import OntologyService

ROOT = Path(__file__).parent.parent
ONTOLOGY_DIR = ROOT / "ontology"
FIXTURES_DIR = ROOT / "tests" / "fixtures"


@pytest.fixture(scope="session")
def ontology_service() -> OntologyService:
    return OntologyService(ONTOLOGY_DIR)


def load_mapping(file_name: str) -> DatasetMapping:
    """Read a mapping from the fixtures folder."""
    return mapping_from_dict(json.loads((FIXTURES_DIR / file_name).read_text(encoding="utf-8")))


def load_tables(mapping: DatasetMapping) -> dict[str, pd.DataFrame]:
    """Read the fixture files that a mapping needs."""
    return {file.file: read_csv(FIXTURES_DIR / file.file) for file in mapping.files}
