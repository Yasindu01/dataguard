"""Endpoints for datasets, their mappings and their validation.

Each endpoint names the action it needs (``Reader`` or ``Analyst``); the check itself is done
in one place, ``api/security.py``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile

from dataguard.api.dependencies import (
    get_dataset_service,
    get_matching_service,
    get_validation_service,
)
from dataguard.api.security import Analyst, Reader
from dataguard.domain.dataset import Dataset, MappingVersion
from dataguard.domain.matching import ColumnChoice
from dataguard.domain.validation import ValidationResult
from dataguard.services.dataset_service import DatasetService, Upload
from dataguard.services.matching.service import MatchingService
from dataguard.services.validation import ValidationService

router = APIRouter(prefix="/datasets", tags=["datasets"])

Datasets = Annotated[DatasetService, Depends(get_dataset_service)]
Validation = Annotated[ValidationService, Depends(get_validation_service)]
Matching = Annotated[MatchingService, Depends(get_matching_service)]


@router.post("", status_code=201)
def upload_dataset(
    datasets: Datasets,
    user: Analyst,
    files: Annotated[list[UploadFile], File(description="One or more CSV files")],
    name: Annotated[str, Form(min_length=1, max_length=200)],
) -> Dataset:
    """Upload CSV files as one dataset."""
    return datasets.create(name, [Upload(file.filename or "", file.file) for file in files])


@router.get("")
def list_datasets(datasets: Datasets, user: Reader) -> list[Dataset]:
    """List all datasets, the newest first."""
    return datasets.list_all()


@router.get("/{dataset_id}")
def read_dataset(dataset_id: str, datasets: Datasets, user: Reader) -> Dataset:
    """Show one dataset."""
    return datasets.get(dataset_id)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: str, datasets: Datasets, user: Analyst) -> None:
    """Delete a dataset with its files and mappings."""
    datasets.delete(dataset_id)


@router.put("/{dataset_id}/mapping")
def save_mapping(
    dataset_id: str,
    datasets: Datasets,
    user: Analyst,
    mapping: Annotated[dict[str, Any], Body()],
) -> MappingVersion:
    """Save a new version of the mapping. This also confirms a proposed mapping."""
    return datasets.save_mapping(dataset_id, mapping)


@router.post("/{dataset_id}/mapping/propose", status_code=201)
def propose_mapping(
    dataset_id: str,
    datasets: Datasets,
    matching: Matching,
    user: Analyst,
    choices: Annotated[list[ColumnChoice] | None, Body(embed=True)] = None,
) -> MappingVersion:
    """Propose a mapping and save it as a proposed version, with the reasons of each match.

    The proposal is not used until it is confirmed with ``PUT /datasets/{id}/mapping``.
    ``choices`` are the Analyst's own decisions for single columns; they are checked too.
    """
    proposal = matching.propose(datasets.load_tables(dataset_id), choices or [])
    return datasets.save_proposal(dataset_id, proposal)


@router.get("/{dataset_id}/mapping")
def read_mapping(dataset_id: str, datasets: Datasets, user: Reader) -> MappingVersion:
    """Show the newest mapping, proposed or confirmed."""
    return datasets.get_mapping(dataset_id)


@router.post("/{dataset_id}/validate")
def validate_dataset(
    dataset_id: str, datasets: Datasets, validation: Validation, user: Analyst
) -> ValidationResult:
    """Validate the dataset with its newest confirmed mapping."""
    mapping = datasets.get_confirmed_mapping(dataset_id).mapping
    return validation.validate(datasets.load_tables(dataset_id), mapping)
