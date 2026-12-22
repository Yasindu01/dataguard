"""Creates the FastAPI application.

This is the only place in the API layer that knows the repositories, because it connects the
parts of the application. The routers use services only.
"""

import logging
from importlib.metadata import version

from fastapi import FastAPI

from dataguard.adapters.embeddings.factory import create_embedding_model
from dataguard.adapters.llm.factory import create_llm_client
from dataguard.api.errors import add_error_handlers
from dataguard.api.routers import auth, datasets, health, runs, users
from dataguard.api.routers import ontology as ontology_routes
from dataguard.config import Settings, load_settings
from dataguard.repositories.database import open_database
from dataguard.repositories.dataset_repository import DatasetRepository
from dataguard.repositories.mapping_repository import MappingRepository
from dataguard.repositories.ontology_change_repository import OntologyChangeRepository
from dataguard.repositories.ontology_version_repository import OntologyVersionRepository
from dataguard.repositories.run_repository import RunRepository
from dataguard.repositories.user_repository import UserRepository
from dataguard.services.assessment import AssessmentService
from dataguard.services.dataset_service import DatasetService
from dataguard.services.events import EventBus, log_event
from dataguard.services.explanations.service import ExplanationService
from dataguard.services.matching.service import MatchingService
from dataguard.services.ontology_service import OntologyService
from dataguard.services.refinement.checks import default_checks
from dataguard.services.refinement.loop import RefinementLoop
from dataguard.services.refinement.service import RefinementService
from dataguard.services.security.tokens import TokenService, resolve_secret
from dataguard.services.security.users import UserService
from dataguard.services.validation import ValidationService
from dataguard.services.versions import VersionService

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API and connect its parts.

    The start-up stops when the token secret is missing or weak, or when the ontology is
    broken. The saved active ontology version is loaded before any service reads it.
    """
    settings = settings or load_settings()
    _show_progress_in_the_log()
    secret = resolve_secret(settings.jwt_secret, settings.insecure_dev_secret)
    ontology = OntologyService(settings.ontology_dir)
    sessions = open_database(settings.db_path)
    versions = VersionService(ontology, OntologyVersionRepository(sessions, settings.versions_dir))
    versions.start()

    app = FastAPI(title="DataGuard API", version=version("dataguard"))
    app.state.ontology_service = ontology
    validation = ValidationService(ontology)
    events = EventBus()
    events.subscribe(log_event)
    app.state.validation_service = validation
    runs_repository = RunRepository(sessions)
    app.state.assessment_service = AssessmentService(
        ontology, validation, runs_repository, events, settings.constraint_weights
    )
    embeddings = create_embedding_model(settings)
    llm = create_llm_client(settings)
    app.state.matching_service = MatchingService(ontology, embeddings, llm, settings.matching)
    app.state.explanation_service = ExplanationService(
        ontology, llm, runs_repository, settings.explanation_rounds
    )
    app.state.version_service = versions
    refinement = settings.refinement
    loop = RefinementLoop(
        llm,
        embeddings,
        default_checks(embeddings, refinement.reuse_threshold),
        refinement.max_rounds,
        refinement.context_terms,
    )
    app.state.refinement_service = RefinementService(
        ontology, OntologyChangeRepository(sessions), loop, versions
    )
    user_service = UserService(UserRepository(sessions))
    _create_first_admin(user_service, settings)
    app.state.user_service = user_service
    app.state.token_service = TokenService(secret, settings.token_minutes)
    app.state.token_minutes = settings.token_minutes
    app.state.report_plotly = settings.report_plotly
    app.state.dataset_service = DatasetService(
        DatasetRepository(sessions),
        MappingRepository(sessions),
        ontology,
        settings.data_dir,
        settings.max_file_bytes,
    )
    add_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(datasets.router)
    app.include_router(runs.router)
    app.include_router(ontology_routes.router)
    return app


def _create_first_admin(users: UserService, settings: Settings) -> None:
    """Create the first Admin from the environment, only when there is no user yet."""
    admin = users.bootstrap_admin(settings.admin_username, settings.admin_password)
    if admin is not None:
        logger.info("Created the first Admin '%s'", admin.username)
    elif not users.list_users():
        logger.warning(
            "There is no user. Set DATAGUARD_ADMIN_USERNAME and DATAGUARD_ADMIN_PASSWORD "
            "and restart to create the first Admin."
        )


def _show_progress_in_the_log() -> None:
    """Write the messages of DataGuard (such as the progress of a run) to the server output.

    The web server sets up only its own loggers, so without this the messages at level INFO
    would not be shown.
    """
    logger = logging.getLogger("dataguard")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s: %(name)s: %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
