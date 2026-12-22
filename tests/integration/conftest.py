"""Fixtures shared by the API tests.

Each test API has its own database and one user per role, all with ``PASSWORD``:
``root`` (Admin, created at start-up from the environment), ``cora`` (Ontology Curator),
``ann`` (Analyst) and ``vic`` (Viewer).
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dataguard.api.app import create_app
from dataguard.config import load_settings
from dataguard.domain.user import ANALYST, CURATOR, VIEWER
from tests.conftest import ONTOLOGY_DIR

SECRET = "a-test-secret-that-is-long-enough-for-hs256"
PASSWORD = "password-for-tests"
USERS = {"root": "admin", "cora": CURATOR, "ann": ANALYST, "vic": VIEWER}


def test_environment(tmp_path) -> dict[str, str]:
    """The settings of a test API, as environment variables."""
    return {
        "DATAGUARD_ONTOLOGY_DIR": str(ONTOLOGY_DIR),
        "DATAGUARD_DB_PATH": str(tmp_path / "test.db"),
        "DATAGUARD_DATA_DIR": str(tmp_path / "datasets"),
        "DATAGUARD_VERSIONS_DIR": str(tmp_path / "versions"),
        "DATAGUARD_JWT_SECRET": SECRET,
        "DATAGUARD_ADMIN_USERNAME": "root",
        "DATAGUARD_ADMIN_PASSWORD": PASSWORD,
    }


test_environment.__test__ = False  # a helper, not a test


@pytest.fixture
def app(tmp_path) -> FastAPI:
    """An API with its own empty database and data folder, and one user per role."""
    application = create_app(load_settings(test_environment(tmp_path)))
    for username, role in USERS.items():
        if username != "root":
            application.state.user_service.create(username, PASSWORD, role)
    return application


def auth_headers(app: FastAPI, username: str) -> dict[str, str]:
    """The header that logs ``username`` in."""
    user = app.state.user_service.get(username)
    return {"Authorization": f"Bearer {app.state.token_service.create(user)}"}


@pytest.fixture
def client(app) -> TestClient:
    """A client logged in as the Analyst, who may work with data."""
    return TestClient(app, headers=auth_headers(app, "ann"))


@pytest.fixture
def client_as(app):
    """Build a client logged in as another user."""

    def make(username: str) -> TestClient:
        return TestClient(app, headers=auth_headers(app, username))

    return make


@pytest.fixture
def anonymous(app) -> TestClient:
    """A client that is not logged in."""
    return TestClient(app)
