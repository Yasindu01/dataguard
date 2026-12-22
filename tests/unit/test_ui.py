import httpx
import pytest
from streamlit.testing.v1 import AppTest

from dataguard.ui import api_client
from dataguard.ui.api_client import Api, ApiError, NotFoundError, fetch_health
from dataguard.ui.common import percent, plain, short_time
from tests.conftest import ROOT

APP_FILE = str(ROOT / "src" / "dataguard" / "ui" / "app.py")


def test_fetch_health_returns_the_api_answer():
    answer = {"status": "ok", "ontology_version": "1.2.3"}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=answer))

    assert fetch_health("http://api", transport) == answer


@pytest.mark.parametrize(
    "response", [httpx.Response(500), httpx.Response(200, text="this is not JSON")]
)
def test_fetch_health_reports_a_bad_answer(response):
    transport = httpx.MockTransport(lambda request: response)

    with pytest.raises(ApiError):
        fetch_health("http://api", transport)


def test_page_shows_an_error_when_the_api_is_down(monkeypatch):
    def fail(url: str) -> None:
        raise ApiError("no answer")

    monkeypatch.setattr(api_client, "fetch_health", fail)

    page = AppTest.from_file(APP_FILE).run(timeout=30)

    assert page.error[0].value == "no answer"


def answer(status, body):
    return httpx.MockTransport(lambda request: httpx.Response(status, json=body))


def test_log_in_returns_the_token_and_sends_a_form():
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(200, json={"access_token": "abc", "token_type": "bearer"})

    token = api_client.log_in("http://api", "ann", "secret words", httpx.MockTransport(handle))

    assert token == "abc"
    assert seen[0].url.path == "/auth/token"
    assert seen[0].content == b"username=ann&password=secret+words"


def test_a_wrong_login():
    with pytest.raises(api_client.NotLoggedInError, match="Wrong user name"):
        api_client.log_in("http://api", "ann", "x", answer(401, {"detail": "no"}))


def test_a_login_with_a_broken_answer():
    with pytest.raises(ApiError):
        api_client.log_in("http://api", "ann", "x", answer(200, {"no": "token"}))


def test_fetch_me_sends_the_token():
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(200, json={"username": "ann", "role": "analyst"})

    me = api_client.fetch_me("http://api", "abc", httpx.MockTransport(handle))

    assert me["role"] == "analyst"
    assert seen[0].headers["authorization"] == "Bearer abc"


def test_fetch_me_with_an_expired_token():
    with pytest.raises(api_client.NotLoggedInError, match="expired"):
        api_client.fetch_me("http://api", "old", answer(401, {}))
    with pytest.raises(ApiError):
        api_client.fetch_me("http://api", "abc", answer(500, {}))


HEALTH = {"status": "ok", "ontology_version": "1.2.3"}


def test_the_page_logs_in_and_keeps_the_token(monkeypatch):
    monkeypatch.setattr(api_client, "fetch_health", lambda url: HEALTH)
    monkeypatch.setattr(api_client, "log_in", lambda url, user, password: f"token-of-{user}")
    monkeypatch.setattr(
        api_client,
        "fetch_me",
        lambda url, token: {"username": token[9:], "role": "analyst", "actions": []},
    )
    monkeypatch.setattr(api_client.Api, "get", lambda self, path, **params: [])
    page = AppTest.from_file(APP_FILE).run(timeout=30)

    page.text_input[0].input("ann")
    page.text_input[1].input("a long password")
    page.button[0].click().run(timeout=30)

    assert page.session_state["token"] == "token-of-ann"
    assert page.sidebar.markdown[0].value == "Logged in as ann (analyst)"
    assert "1\\.2\\.3" in page.sidebar.caption[0].value


def test_a_wrong_login_on_the_page(monkeypatch):
    def refuse(url, user, password):
        raise api_client.NotLoggedInError("Wrong user name or password")

    monkeypatch.setattr(api_client, "fetch_health", lambda url: HEALTH)
    monkeypatch.setattr(api_client, "log_in", refuse)
    page = AppTest.from_file(APP_FILE).run(timeout=30)

    page.text_input[0].input("ann")
    page.button[0].click().run(timeout=30)

    assert page.error[0].value == "Wrong user name or password"
    assert "token" not in page.session_state


def test_an_expired_token_asks_for_a_new_login(monkeypatch):
    def expired(url, token):
        raise api_client.NotLoggedInError("Your login has expired. Please log in again.")

    monkeypatch.setattr(api_client, "fetch_health", lambda url: HEALTH)
    monkeypatch.setattr(api_client, "fetch_me", expired)
    page = AppTest.from_file(APP_FILE)
    page.session_state["token"] = "old"

    page.run(timeout=30)

    assert page.warning[0].value == "Your login has expired. Please log in again."
    assert "token" not in page.session_state
    assert len(page.text_input) == 2


def test_log_out(monkeypatch):
    monkeypatch.setattr(api_client, "fetch_health", lambda url: HEALTH)
    monkeypatch.setattr(
        api_client,
        "fetch_me",
        lambda url, token: {"username": "ann", "role": "viewer", "actions": []},
    )
    monkeypatch.setattr(api_client.Api, "get", lambda self, path, **params: [])
    page = AppTest.from_file(APP_FILE)
    page.session_state["token"] = "abc"
    page.run(timeout=30)

    page.button(key="log_out").click().run(timeout=30)

    assert "token" not in page.session_state


def test_the_api_client_explains_every_failure():
    wrong_input = {"detail": [{"loc": ["body", "name"], "msg": "too short"}]}

    with pytest.raises(NotFoundError, match="no such run"):
        Api("http://api", "t", answer(404, {"detail": "no such run"})).get("/runs/x")
    with pytest.raises(ApiError, match="name: too short"):
        Api("http://api", "t", answer(422, wrong_input)).post("/users")
    with pytest.raises(ApiError, match="status 500"):
        Api("http://api", "t", answer(500, {})).delete("/runs/x")


def test_the_api_client_when_nobody_answers():
    def fail(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ApiError, match="did not answer"):
        Api("http://api", "t", httpx.MockTransport(fail)).get("/runs")


def test_an_answer_that_is_not_json():
    page = httpx.MockTransport(lambda request: httpx.Response(200, text="<html>"))

    with pytest.raises(ApiError, match="not JSON"):
        Api("http://api", "t", page).get("/runs")


def test_text_from_the_data_cannot_become_markdown():
    assert plain("![x](http://evil)") == r"\!\[x\]\(http\://evil\)"
    assert plain("two\nlines") == "two lines"


def test_small_formats():
    assert short_time("2026-01-31T10:24:00.1+00:00") == "2026-01-31 10:24"
    assert short_time(None) == ""
    assert (percent(0.927), percent(None)) == ("92.7%", "n/a")
