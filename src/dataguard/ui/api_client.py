"""Small HTTP client used by the UI to talk to the API.

Three functions work without a login or for the login itself. Everything else goes through
``Api``, which sends the token and turns every failure into an ``ApiError`` with a message
that can be shown to the user.
"""

from typing import Any

import httpx

TIMEOUT = 10.0
LONG_TIMEOUT = 600.0
"""For requests that may ask a language model several times or check a large dataset."""


class ApiError(Exception):
    """The API could not be reached or returned an error."""


class NotLoggedInError(ApiError):
    """The login failed, or the token is no longer valid (for example, it expired)."""


class NotFoundError(ApiError):
    """The API answered that the requested thing does not exist."""


def _client(api_url: str, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(base_url=api_url, transport=transport, timeout=TIMEOUT)


def fetch_health(api_url: str, transport: httpx.BaseTransport | None = None) -> dict[str, str]:
    """Call ``GET /health``. Tests pass a ``transport`` to avoid real network calls."""
    try:
        with _client(api_url, transport) as client:
            response = client.get("/health")
            response.raise_for_status()
            health: dict[str, str] = response.json()
            return health
    except (httpx.HTTPError, ValueError) as error:
        raise ApiError(f"The API at {api_url} did not answer correctly: {error}") from error


def log_in(
    api_url: str, username: str, password: str, transport: httpx.BaseTransport | None = None
) -> str:
    """Call ``POST /auth/token`` and return the token. The password is not kept."""
    try:
        with _client(api_url, transport) as client:
            response = client.post("/auth/token", data={"username": username, "password": password})
            if response.status_code == 401:
                raise NotLoggedInError("Wrong user name or password")
            response.raise_for_status()
            return str(response.json()["access_token"])
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise ApiError(f"The API at {api_url} did not answer correctly: {error}") from error


def fetch_me(
    api_url: str, token: str, transport: httpx.BaseTransport | None = None
) -> dict[str, Any]:
    """Call ``GET /auth/me``: who is logged in, with which role and which allowed actions."""
    me: dict[str, Any] = Api(api_url, token, transport).get("/auth/me")
    return me


class Api:
    """Calls the API as one logged-in user."""

    def __init__(
        self, api_url: str, token: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        """Keep the address and the token."""
        self._api_url = api_url
        self._headers = {"Authorization": f"Bearer {token}"}
        self._transport = transport

    def get(self, path: str, **params: Any) -> Any:
        """Read something and return the parsed JSON."""
        return self._json("GET", path, params=params)

    def post(self, path: str, json: Any = None) -> Any:
        """Create something or start an action. This may take long."""
        return self._json("POST", path, json=json, timeout=LONG_TIMEOUT)

    def put(self, path: str, json: Any) -> Any:
        """Replace something."""
        return self._json("PUT", path, json=json)

    def delete(self, path: str) -> None:
        """Delete something."""
        self._send("DELETE", path)

    def upload(self, path: str, name: str, files: list[tuple[str, bytes]]) -> Any:
        """Send CSV files with the name of the new dataset."""
        parts = [("files", (file_name, content, "text/csv")) for file_name, content in files]
        return self._json("POST", path, data={"name": name}, files=parts, timeout=LONG_TIMEOUT)

    def download(self, path: str, **params: Any) -> bytes:
        """Return a file as bytes."""
        return self._send("GET", path, params=params).content

    def _json(self, method: str, path: str, **options: Any) -> Any:
        response = self._send(method, path, **options)
        try:
            return response.json()
        except ValueError as error:
            raise ApiError(f"The answer of the API is not JSON: {error}") from error

    def _send(self, method: str, path: str, **options: Any) -> httpx.Response:
        try:
            with _client(self._api_url, self._transport) as client:
                response = client.request(method, path, headers=self._headers, **options)
        except httpx.HTTPError as error:
            raise ApiError(f"The API at {self._api_url} did not answer: {error}") from error
        if response.status_code == 401:
            raise NotLoggedInError("Your login has expired. Please log in again.")
        if response.status_code == 404:
            raise NotFoundError(_reason(response))
        if response.is_error:
            raise ApiError(_reason(response))
        return response


def _reason(response: httpx.Response) -> str:
    """The message of the API. Wrong input gives a list with one message per field."""
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"The API answered with status {response.status_code}"
    if isinstance(detail, list):
        return "; ".join(f"{item['loc'][-1]}: {item['msg']}" for item in detail)
    return str(detail)
