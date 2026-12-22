"""The interface of every language model adapter.

Design pattern: Adapter. Services know only ``LLMClient``. Each provider (Gemini, Qwen, the
fake used in tests) is wrapped in a class that fits this interface, so a provider can be
changed without changing any service.
"""

import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

import jsonschema

JsonSchema = Mapping[str, Any]

logger = logging.getLogger(__name__)


class LLMUnavailableError(RuntimeError):
    """The model gave no usable answer: no connection, a timeout, or wrong JSON."""


class LLMClient(ABC):
    """Sends a prompt and returns a JSON answer that is checked against a schema.

    The sending is done by each adapter in ``_send``. Everything else is the same for all
    providers and is done here: one retry, the JSON parsing and the schema check.
    """

    def __init__(self, timeout_seconds: float, retries: int = 1) -> None:
        """Keep the timeout of one request and the number of retries after a failure."""
        self.timeout_seconds = timeout_seconds
        self.retries = retries

    def ask_json(self, prompt: str, schema: JsonSchema) -> dict[str, Any]:
        """Return the answer as a dict that follows ``schema``.

        Every kind of failure becomes ``LLMUnavailableError``, so a caller needs only one
        ``except`` and can continue without the model.
        """
        errors = []
        for _ in range(1 + self.retries):
            try:
                return _parse(self._send(prompt, schema), schema)
            except LLMUnavailableError as error:
                logger.warning("The language model gave no usable answer: %s", error)
                errors.append(str(error))
        raise LLMUnavailableError("; ".join(errors))

    @abstractmethod
    def _send(self, prompt: str, schema: JsonSchema) -> str:
        """Send the prompt and return the text of the answer.

        An adapter must turn every error of its provider into ``LLMUnavailableError``.
        """


def _parse(text: str, schema: JsonSchema) -> dict[str, Any]:
    """Parse the text and check it against the schema."""
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as error:
        raise LLMUnavailableError(f"the answer is not JSON: {error}") from error
    try:
        jsonschema.validate(answer, schema)
    except jsonschema.ValidationError as error:
        raise LLMUnavailableError(f"the answer does not fit the schema: {error.message}") from error
    if not isinstance(answer, dict):
        raise LLMUnavailableError("the answer is not a JSON object")
    return answer
