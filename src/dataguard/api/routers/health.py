"""Health check endpoint."""

from importlib.metadata import version
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from dataguard.api.dependencies import get_ontology_service
from dataguard.services.ontology_service import OntologyService

router = APIRouter()


class HealthResponse(BaseModel):
    """Answer of ``GET /health``."""

    status: str
    version: str
    ontology_version: str


@router.get("/health")
def read_health(
    ontology_service: Annotated[OntologyService, Depends(get_ontology_service)],
) -> HealthResponse:
    """Report that the API is running and which versions of DataGuard and the ontology it uses."""
    return HealthResponse(
        status="ok", version=version("dataguard"), ontology_version=ontology_service.version
    )
