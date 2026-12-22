import logging

from fastapi.testclient import TestClient

from dataguard.api.app import create_app
from dataguard.config import load_settings
from tests.integration.conftest import test_environment


def test_health_returns_status_and_ontology_version(ontology_service, tmp_path):
    client = TestClient(create_app(load_settings(test_environment(tmp_path))))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "1.0.0",
        "ontology_version": ontology_service.version,
    }


def test_progress_messages_are_shown_by_the_server(tmp_path):
    create_app(load_settings(test_environment(tmp_path)))

    logger = logging.getLogger("dataguard")
    assert logger.handlers
    assert logger.isEnabledFor(logging.INFO)
