"""Shared FastAPI dependencies."""

from typing import cast

from fastapi import Request

from dataguard.services.assessment import AssessmentService
from dataguard.services.dataset_service import DatasetService
from dataguard.services.explanations.service import ExplanationService
from dataguard.services.matching.service import MatchingService
from dataguard.services.ontology_service import OntologyService
from dataguard.services.refinement.service import RefinementService
from dataguard.services.security.users import UserService
from dataguard.services.validation import ValidationService
from dataguard.services.versions import VersionService


def get_ontology_service(request: Request) -> OntologyService:
    """Return the ontology service created at start-up."""
    return cast(OntologyService, request.app.state.ontology_service)


def get_dataset_service(request: Request) -> DatasetService:
    """Return the dataset service created at start-up."""
    return cast(DatasetService, request.app.state.dataset_service)


def get_assessment_service(request: Request) -> AssessmentService:
    """Return the assessment service created at start-up."""
    return cast(AssessmentService, request.app.state.assessment_service)


def get_explanation_service(request: Request) -> ExplanationService:
    """Return the explanation service created at start-up."""
    return cast(ExplanationService, request.app.state.explanation_service)


def get_matching_service(request: Request) -> MatchingService:
    """Return the matching service created at start-up."""
    return cast(MatchingService, request.app.state.matching_service)


def get_validation_service(request: Request) -> ValidationService:
    """Return the validation service created at start-up."""
    return cast(ValidationService, request.app.state.validation_service)


def get_user_service(request: Request) -> UserService:
    """Return the user service created at start-up."""
    return cast(UserService, request.app.state.user_service)


def get_refinement_service(request: Request) -> RefinementService:
    """Return the ontology refinement service created at start-up."""
    return cast(RefinementService, request.app.state.refinement_service)


def get_version_service(request: Request) -> VersionService:
    """Return the ontology version service created at start-up."""
    return cast(VersionService, request.app.state.version_service)
