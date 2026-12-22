"""Endpoints for ontology changes and ontology versions."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from dataguard.api.dependencies import (
    get_dataset_service,
    get_refinement_service,
    get_version_service,
)
from dataguard.api.security import Curator, Reader
from dataguard.domain.ontology_change import OntologyChange
from dataguard.domain.ontology_version import Activation, OntologyVersion, VersionDiff
from dataguard.services.dataset_service import DatasetService
from dataguard.services.refinement.service import RefinementService
from dataguard.services.versions import VersionService

router = APIRouter(prefix="/ontology", tags=["ontology"])

Refinement = Annotated[RefinementService, Depends(get_refinement_service)]
Versions = Annotated[VersionService, Depends(get_version_service)]
Datasets = Annotated[DatasetService, Depends(get_dataset_service)]


class QuestionRequest(BaseModel):
    """A competency question in plain English, with an optional note."""

    question: str = Field(min_length=5, max_length=500)
    note: str = Field(default="", max_length=1000)


class ColumnRequest(BaseModel):
    """An unmapped column of a dataset, for which a property should be proposed."""

    dataset_id: str
    file: str
    column: str
    note: str = Field(default="", max_length=1000)


@router.get("/changes")
def list_changes(refinement: Refinement, user: Reader) -> list[OntologyChange]:
    """List every proposed change, the newest first."""
    return refinement.list_changes()


@router.post("/changes", status_code=201)
def propose_change(
    request: QuestionRequest, refinement: Refinement, user: Curator
) -> OntologyChange:
    """Ask the model for a proposal and verify it (up to the configured number of rounds)."""
    return refinement.propose(request.question, request.note, user.username)


@router.post("/changes/from-column", status_code=201)
def propose_change_for_column(
    request: ColumnRequest, refinement: Refinement, datasets: Datasets, user: Curator
) -> OntologyChange:
    """Propose a property for a column that the newest mapping of the dataset leaves unmapped."""
    mapping = datasets.get_mapping(request.dataset_id).mapping
    tables = datasets.load_tables(request.dataset_id)
    return refinement.propose_for_column(
        tables, mapping, request.file, request.column, request.note, user.username
    )


@router.get("/changes/{change_id}")
def read_change(change_id: str, refinement: Refinement, user: Reader) -> OntologyChange:
    """Show one change with every round and check."""
    return refinement.get(change_id)


@router.post("/changes/{change_id}/approve")
def approve_change(change_id: str, refinement: Refinement, user: Curator) -> OntologyChange:
    """Approve a verified change. It is not published yet."""
    return refinement.approve(change_id, user.username)


@router.post("/changes/{change_id}/reject")
def reject_change(
    change_id: str,
    refinement: Refinement,
    user: Curator,
    reason: Annotated[str, Body(embed=True, max_length=1000)] = "",
) -> OntologyChange:
    """Reject a change, with a reason."""
    return refinement.reject(change_id, user.username, reason)


@router.post("/changes/{change_id}/publish")
def publish_change(change_id: str, refinement: Refinement, user: Curator) -> OntologyChange:
    """Publish an approved change as a new ontology version, after checking it again."""
    return refinement.publish(change_id, user.username)


@router.get("/versions")
def list_versions(versions: Versions, user: Reader) -> list[OntologyVersion]:
    """List every saved version, the newest first."""
    return versions.list_versions()


@router.get("/versions/history")
def read_history(versions: Versions, user: Reader) -> list[Activation]:
    """List every activation event, the newest first."""
    return versions.history()


@router.get("/versions/diff")
def diff_versions(
    versions: Versions,
    user: Reader,
    from_version: Annotated[int, Query(alias="from")],
    to_version: Annotated[int, Query(alias="to")],
) -> VersionDiff:
    """Show the triples added and removed between two versions, grouped by term."""
    return versions.diff(from_version, to_version)


@router.get("/versions/{number}")
def read_version(number: int, versions: Versions, user: Reader) -> Response:
    """Download the Turtle of one version."""
    return Response(versions.turtle(number), media_type="text/turtle")


@router.post("/versions/{number}/activate")
def activate_version(number: int, versions: Versions, user: Curator) -> OntologyVersion:
    """Make a version active (a rollback when it is older), after the checks pass."""
    return versions.activate(number, user.username)
