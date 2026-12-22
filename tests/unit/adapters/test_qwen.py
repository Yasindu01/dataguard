"""The Qwen adapter, with its HTTP layer replaced: no request leaves the machine."""

import json

import httpx2
import pytest

from dataguard.adapters.llm.base import LLMUnavailableError
from dataguard.adapters.llm.qwen import QwenClient

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
BASE_URL = "https://dashscope.test/compatible-mode/v1"


def completion(text: str | None) -> dict:
    return {
        "id": "1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}
        ],
    }


def client(handler) -> QwenClient:
    http = httpx2.Client(transport=httpx2.MockTransport(handler))
    return QwenClient("test-key", BASE_URL, "test-model", timeout_seconds=5, http_client=http)


def test_request_asks_for_json_and_gives_the_schema():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(200, json=completion('{"answer": "ok"}'))

    assert client(handler).ask_json("the prompt", SCHEMA) == {"answer": "ok"}

    request = requests[0]
    body = json.loads(request.content)
    assert str(request.url) == f"{BASE_URL}/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    assert body["model"] == "test-model"
    assert body["response_format"] == {"type": "json_object"}
    assert json.dumps(SCHEMA) in body["messages"][0]["content"]
    assert body["messages"][1] == {"role": "user", "content": "the prompt"}


def test_timeout_is_retried_once_then_reported():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx2.ReadTimeout("too slow", request=request)

    with pytest.raises(LLMUnavailableError, match="Qwen"):
        client(handler).ask_json("the prompt", SCHEMA)
    assert len(calls) == 2


def test_malformed_json_becomes_unavailable():
    def handler(request):
        return httpx2.Response(200, json=completion("{broken"))

    with pytest.raises(LLMUnavailableError, match="not JSON"):
        client(handler).ask_json("the prompt", SCHEMA)


def test_wrong_key_becomes_unavailable():
    def handler(request):
        return httpx2.Response(401, json={"error": {"message": "invalid key"}})

    with pytest.raises(LLMUnavailableError, match="Qwen"):
        client(handler).ask_json("the prompt", SCHEMA)


def test_empty_answer_becomes_unavailable():
    def handler(request):
        return httpx2.Response(200, json=completion(None))

    with pytest.raises(LLMUnavailableError, match="empty"):
        client(handler).ask_json("the prompt", SCHEMA)
