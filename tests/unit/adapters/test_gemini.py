"""The Gemini adapter, with its HTTP layer replaced: no request leaves the machine."""

import json

import httpx
import pytest

from dataguard.adapters.llm.base import LLMUnavailableError
from dataguard.adapters.llm.gemini import GeminiClient

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}


def answer_with(text: str) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


def client(handler) -> GeminiClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiClient("test-key", "test-model", timeout_seconds=5, http_client=http)


def test_request_asks_for_json_that_follows_the_schema():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=answer_with('{"answer": "ok"}'))

    assert client(handler).ask_json("the prompt", SCHEMA) == {"answer": "ok"}

    request = requests[0]
    body = json.loads(request.content)
    assert "test-model:generateContent" in str(request.url)
    assert request.headers["x-goog-api-key"] == "test-key"
    assert body["contents"][0]["parts"][0]["text"] == "the prompt"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseJsonSchema"] == SCHEMA
    assert body["generationConfig"]["temperature"] == 0


def test_timeout_is_retried_once_then_reported():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(LLMUnavailableError, match="Gemini"):
        client(handler).ask_json("the prompt", SCHEMA)
    assert len(calls) == 2


def test_malformed_json_becomes_unavailable():
    def handler(request):
        return httpx.Response(200, json=answer_with("this is not JSON"))

    with pytest.raises(LLMUnavailableError, match="not JSON"):
        client(handler).ask_json("the prompt", SCHEMA)


def test_answer_outside_the_schema_becomes_unavailable():
    def handler(request):
        return httpx.Response(200, json=answer_with('{"answer": 42}'))

    with pytest.raises(LLMUnavailableError, match="schema"):
        client(handler).ask_json("the prompt", SCHEMA)


def test_server_error_becomes_unavailable():
    def handler(request):
        error = {"error": {"code": 500, "message": "broken", "status": "INTERNAL"}}
        return httpx.Response(500, json=error)

    with pytest.raises(LLMUnavailableError, match="Gemini"):
        client(handler).ask_json("the prompt", SCHEMA)


def test_empty_answer_becomes_unavailable():
    def handler(request):
        return httpx.Response(200, json={"candidates": []})

    with pytest.raises(LLMUnavailableError, match="empty"):
        client(handler).ask_json("the prompt", SCHEMA)
