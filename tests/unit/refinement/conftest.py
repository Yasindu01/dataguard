"""A small refinement system with its own database and its own ontology service."""

from dataclasses import dataclass

import pytest

from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.adapters.llm.fake import FakeLLM
from dataguard.repositories.database import open_database
from dataguard.repositories.ontology_change_repository import OntologyChangeRepository
from dataguard.repositories.ontology_version_repository import OntologyVersionRepository
from dataguard.services.ontology_service import OntologyService
from dataguard.services.refinement.checks import default_checks
from dataguard.services.refinement.loop import RefinementLoop
from dataguard.services.refinement.service import RefinementService
from dataguard.services.validation import ValidationService
from dataguard.services.versions import VersionService
from tests.conftest import ONTOLOGY_DIR


@dataclass
class System:
    ontology: OntologyService
    llm: FakeLLM
    versions: VersionService
    refinement: RefinementService
    validation: ValidationService
    version_repository: OntologyVersionRepository


@pytest.fixture
def make_system(tmp_path):
    """Build a system whose model gives ``answers`` in order."""

    def make(answers=(), max_rounds=3) -> System:
        sessions = open_database(tmp_path / "test.db")
        ontology = OntologyService(ONTOLOGY_DIR)
        validation = ValidationService(ontology)
        version_repository = OntologyVersionRepository(sessions, tmp_path / "versions")
        versions = VersionService(ontology, version_repository)
        versions.start()
        llm = FakeLLM(answers, retries=0)
        embeddings = TfidfEmbeddings()
        loop = RefinementLoop(llm, embeddings, default_checks(embeddings, 0.8), max_rounds, 15)
        refinement = RefinementService(ontology, OntologyChangeRepository(sessions), loop, versions)
        return System(ontology, llm, versions, refinement, validation, version_repository)

    return make
