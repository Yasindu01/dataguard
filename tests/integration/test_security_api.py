"""Login, tokens and the access matrix, tested through the API."""

import base64
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from dataguard.api.app import create_app
from dataguard.config import load_settings
from dataguard.domain.user import ADMIN, ANALYST, CURATOR, VIEWER
from dataguard.services.security.permissions import (
    CHANGE_ONTOLOGY,
    MANAGE_USERS,
    READ,
    WORK_WITH_DATA,
    is_allowed,
)
from dataguard.services.security.tokens import InsecureSecretError
from tests.integration.conftest import (
    PASSWORD,
    SECRET,
    USERS,
    auth_headers,
    test_environment,
)
from tests.integration.test_runs_api import assessed

# Every protected endpoint with the action it needs: the access matrix seen from the API.
ENDPOINTS = [
    ("GET", "/auth/me", READ),
    ("GET", "/users", MANAGE_USERS),
    ("POST", "/users", MANAGE_USERS),
    ("PUT", "/users/{username}/role", MANAGE_USERS),
    ("POST", "/users/{username}/deactivate", MANAGE_USERS),
    ("POST", "/datasets", WORK_WITH_DATA),
    ("GET", "/datasets", READ),
    ("GET", "/datasets/{dataset_id}", READ),
    ("DELETE", "/datasets/{dataset_id}", WORK_WITH_DATA),
    ("PUT", "/datasets/{dataset_id}/mapping", WORK_WITH_DATA),
    ("POST", "/datasets/{dataset_id}/mapping/propose", WORK_WITH_DATA),
    ("GET", "/datasets/{dataset_id}/mapping", READ),
    ("POST", "/datasets/{dataset_id}/validate", WORK_WITH_DATA),
    ("POST", "/datasets/{dataset_id}/assess", WORK_WITH_DATA),
    ("GET", "/runs", READ),
    ("GET", "/runs/{run_id}", READ),
    ("POST", "/runs/{run_id}/explanation", WORK_WITH_DATA),
    ("GET", "/runs/{run_id}/report.html", READ),
    ("GET", "/runs/{run_id}/export", READ),
    ("DELETE", "/runs/{run_id}", WORK_WITH_DATA),
    ("GET", "/ontology/changes", READ),
    ("POST", "/ontology/changes", CHANGE_ONTOLOGY),
    ("POST", "/ontology/changes/from-column", CHANGE_ONTOLOGY),
    ("GET", "/ontology/changes/{change_id}", READ),
    ("POST", "/ontology/changes/{change_id}/approve", CHANGE_ONTOLOGY),
    ("POST", "/ontology/changes/{change_id}/reject", CHANGE_ONTOLOGY),
    ("POST", "/ontology/changes/{change_id}/publish", CHANGE_ONTOLOGY),
    ("GET", "/ontology/versions", READ),
    ("GET", "/ontology/versions/history", READ),
    ("GET", "/ontology/versions/diff", READ),
    ("GET", "/ontology/versions/{number}", READ),
    ("POST", "/ontology/versions/{number}/activate", CHANGE_ONTOLOGY),
]
OPEN_ENDPOINTS = {("GET", "/health"), ("POST", "/auth/token")}
ROLES = {ADMIN: "root", CURATOR: "cora", ANALYST: "ann", VIEWER: "vic"}
# Path values that exist nowhere, so that an allowed call changes nothing.
PATH_VALUES = {
    "username": "nobody",
    "dataset_id": "none",
    "run_id": "none",
    "change_id": "none",
    "number": "99",
}


@pytest.fixture(scope="module")
def shared_app(tmp_path_factory):
    """One API for the matrix tests: every call there is refused or changes nothing."""
    application = create_app(load_settings(test_environment(tmp_path_factory.mktemp("api"))))
    for username, role in USERS.items():
        if username != "root":
            application.state.user_service.create(username, PASSWORD, role)
    return application


def call(client: TestClient, method: str, path: str):
    return client.request(method, path.format(**PATH_VALUES))


def api_routes(routes):
    """Every API route, also inside included routers."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from api_routes(route.original_router.routes)


def test_every_route_is_in_the_matrix_and_needs_one_action(shared_app):
    found = {}
    for route in api_routes(shared_app.routes):
        for method in route.methods:
            actions = [
                d.call.action
                for d in route.dependant.dependencies
                for d in [d, *d.dependencies]
                if hasattr(d.call, "action")
            ]
            found[(method, route.path)] = actions

    protected = {key: actions for key, actions in found.items() if key not in OPEN_ENDPOINTS}
    assert set(found) - set(protected) == OPEN_ENDPOINTS
    assert protected == {(m, p): [a] for m, p, a in ENDPOINTS}


@pytest.mark.parametrize("role", list(ROLES))
@pytest.mark.parametrize(("method", "path", "action"), ENDPOINTS)
def test_every_role_on_every_endpoint(shared_app, role, method, path, action):
    client = TestClient(shared_app, headers=auth_headers(shared_app, ROLES[role]))

    response = call(client, method, path)

    if is_allowed(role, action):
        assert response.status_code not in (401, 403), response.text
    else:
        assert response.status_code == 403
        assert response.json()["detail"] == f"The role '{role}' may not {action}"


@pytest.mark.parametrize(("method", "path", "action"), ENDPOINTS)
def test_every_endpoint_needs_a_token(shared_app, method, path, action):
    response = call(TestClient(shared_app), method, path)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_health_needs_no_token(anonymous):
    assert anonymous.get("/health").status_code == 200


def log_in(client, username, password=PASSWORD):
    return client.post("/auth/token", data={"username": username, "password": password})


def decode_part(part: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def test_login_returns_a_signed_token_that_expires_in_30_minutes(anonymous):
    response = log_in(anonymous, "ann")

    assert response.status_code == 200
    body = response.json()
    assert (body["token_type"], body["expires_in_minutes"]) == ("bearer", 30)
    header, payload, signature = body["access_token"].split(".")
    assert decode_part(header) == {"alg": "HS256", "typ": "JWT"}
    claims = decode_part(payload)
    assert (claims["sub"], claims["role"]) == ("ann", ANALYST)
    assert claims["exp"] - claims["iat"] == 30 * 60
    assert signature
    me = anonymous.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json() == {"username": "ann", "role": ANALYST, "actions": [WORK_WITH_DATA, READ]}


@pytest.mark.parametrize(("username", "password"), [("ann", "wrong password"), ("ghost", PASSWORD)])
def test_wrong_login_gets_the_same_answer(anonymous, username, password):
    response = log_in(anonymous, username, password)

    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong user name or password"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_an_expired_token_is_refused(app, anonymous):
    user = app.state.user_service.get("ann")
    old = app.state.token_service.create(user, now=datetime.now(UTC) - timedelta(minutes=31))

    response = anonymous.get("/datasets", headers=bearer(old))

    assert response.status_code == 401
    assert response.json() == {"detail": "The token is not valid"}


def test_a_tampered_token_is_refused(app, anonymous):
    header, payload, signature = auth_headers(app, "vic")["Authorization"][7:].split(".")
    claims = decode_part(payload)
    claims["sub"] = "root"  # try to become the Admin
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")

    response = anonymous.get("/users", headers=bearer(f"{header}.{forged}.{signature}"))

    assert response.status_code == 401


def test_a_token_without_a_signature_is_refused(anonymous):
    claims = {
        "sub": "root",
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    unsigned = jwt.encode(claims, None, algorithm="none")

    response = anonymous.get("/users", headers=bearer(unsigned))

    assert response.status_code == 401


def test_a_token_signed_with_another_secret_is_refused(anonymous):
    claims = {
        "sub": "root",
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    other = jwt.encode(claims, "another-secret-that-is-long-enough-123", algorithm="HS256")

    assert anonymous.get("/users", headers=bearer(other)).status_code == 401


def test_a_token_of_a_user_who_no_longer_exists_is_refused(app, anonymous):
    claims = {
        "sub": "gone",
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    token = jwt.encode(claims, SECRET, algorithm="HS256")

    assert anonymous.get("/datasets", headers=bearer(token)).status_code == 401


def test_a_deactivated_user_cannot_log_in_or_use_an_old_token(app, client_as, anonymous):
    old_headers = auth_headers(app, "ann")

    response = client_as("root").post("/users/ann/deactivate")

    assert response.json()["is_active"] is False
    assert log_in(anonymous, "ann").status_code == 401
    assert anonymous.get("/datasets", headers=old_headers).json() == {
        "detail": "The user is deactivated"
    }


def test_the_admin_manages_users(client_as, anonymous):
    admin = client_as("root")

    created = admin.post("/users", json={"username": "amy", "password": PASSWORD, "role": "viewer"})
    changed = admin.put("/users/amy/role", json={"role": "analyst"})

    assert created.status_code == 201
    assert changed.json()["role"] == "analyst"
    assert "amy" in [u["username"] for u in admin.get("/users").json()]
    assert log_in(anonymous, "amy").status_code == 200
    assert (
        admin.post(
            "/users", json={"username": "amy", "password": PASSWORD, "role": "viewer"}
        ).status_code
        == 409
    )
    assert admin.put("/users/amy/role", json={"role": "superuser"}).status_code == 422
    assert admin.post("/users/root/deactivate").status_code == 409  # the last Admin stays


def test_a_role_change_takes_effect_at_once(app, client_as):
    viewer = client_as("vic")
    assert viewer.post("/ontology/changes", json={"question": "Which orders?"}).status_code == 403

    client_as("root").put("/users/vic/role", json={"role": "curator"})

    assert viewer.get("/ontology/changes").status_code == 200
    assert viewer.post("/ontology/versions/99/activate").status_code == 404


def test_an_analyst_deletes_only_their_own_runs(app, client, client_as):
    client_as("root").post(
        "/users", json={"username": "amy", "password": PASSWORD, "role": "analyst"}
    )
    _, run = assessed(client)

    other = client_as("amy").delete(f"/runs/{run['id']}")
    own = client.delete(f"/runs/{run['id']}")

    assert other.status_code == 403
    assert own.status_code == 204
    assert run["created_by"] == "ann"


@pytest.mark.parametrize("secret", [None, "replace-me", "short-secret"])
def test_the_api_refuses_to_start_with_a_missing_or_weak_secret(tmp_path, secret):
    environment = test_environment(tmp_path)
    del environment["DATAGUARD_JWT_SECRET"]
    if secret:
        environment["DATAGUARD_JWT_SECRET"] = secret

    with pytest.raises(InsecureSecretError):
        create_app(load_settings(environment))


@pytest.mark.filterwarnings("ignore:The HMAC key")
def test_the_development_flag_allows_a_random_secret(tmp_path):
    environment = test_environment(tmp_path)
    environment["DATAGUARD_JWT_SECRET"] = "replace-me"
    environment["DATAGUARD_INSECURE_DEV_SECRET"] = "true"

    app = create_app(load_settings(environment))
    response = TestClient(app).post("/auth/token", data={"username": "root", "password": PASSWORD})

    assert response.status_code == 200
    token = response.json()["access_token"]
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, "replace-me", algorithms=["HS256"])


def test_the_first_admin_is_created_only_when_no_user_exists(tmp_path):
    environment = test_environment(tmp_path)
    first = create_app(load_settings(environment))
    environment["DATAGUARD_ADMIN_USERNAME"] = "second"

    second = create_app(load_settings(environment))

    assert [u.username for u in first.state.user_service.list_users()] == ["root"]
    assert [u.username for u in second.state.user_service.list_users()] == ["root"]


def test_no_first_admin_without_the_environment(tmp_path, caplog):
    environment = test_environment(tmp_path)
    del environment["DATAGUARD_ADMIN_PASSWORD"]

    app = create_app(load_settings(environment))

    assert app.state.user_service.list_users() == []
    assert "There is no user" in caplog.text
