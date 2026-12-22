"""The demo script against the real API in memory."""

import pytest
from fastapi.testclient import TestClient
from scripts.demo_seed import seed

from dataguard.api.app import create_app
from dataguard.config import load_settings
from dataguard.ui import api_client
from tests.integration.conftest import PASSWORD, test_environment

ENV = {
    "DATAGUARD_ADMIN_USERNAME": "root",
    "DATAGUARD_ADMIN_PASSWORD": PASSWORD,
    "DATAGUARD_DEMO_CURATOR_PASSWORD": "curator-password",
    "DATAGUARD_DEMO_ANALYST_PASSWORD": "analyst-password",
    "DATAGUARD_DEMO_VIEWER_PASSWORD": "viewer-password",
}


@pytest.fixture
def fresh_api(tmp_path, monkeypatch):
    """An API without demo content. Every call of the script goes to it."""
    app = create_app(load_settings(test_environment(tmp_path)))
    monkeypatch.setattr(api_client, "_client", lambda url, transport=None: TestClient(app))
    return app


def test_the_demo_content_is_created_once_and_no_password_is_printed(fresh_api, capsys):
    seed("http://demo", ENV)
    seed("http://demo", ENV)

    token = api_client.log_in("http://demo", "demo_viewer", "viewer-password")
    viewer = api_client.Api("http://demo", token)
    assert [d["name"] for d in viewer.get("/datasets")] == ["Demo shop"]
    assert [r["status"] for r in viewer.get("/runs")] == ["completed"]
    roles = {u.username: u.role for u in fresh_api.state.user_service.list_users()}
    assert roles == {
        "root": "admin",
        "demo_curator": "curator",
        "demo_analyst": "analyst",
        "demo_viewer": "viewer",
    }
    printed = capsys.readouterr().out
    assert not any(value in printed for name, value in ENV.items() if "PASSWORD" in name)


def test_a_placeholder_password_is_refused(fresh_api):
    with pytest.raises(SystemExit, match="DATAGUARD_DEMO_VIEWER_PASSWORD"):
        seed("http://demo", {**ENV, "DATAGUARD_DEMO_VIEWER_PASSWORD": "replace-me"})
