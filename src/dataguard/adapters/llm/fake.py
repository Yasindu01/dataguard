"""A language model with prepared answers, used by the tests instead of a real provider."""

import json
from collections.abc import Callable, Iterable
from typing import Any

from dataguard.adapters.llm.base import JsonSchema, LLMClient, LLMUnavailableError

TIMEOUT = "<timeout>"
"""An answer that makes ``FakeLLM`` act as if the request had timed out."""


class FakeLLM(LLMClient):
    """Returns prepared answers in order and remembers every prompt it received.

    An answer can be a dict (sent as JSON), a text (sent as it is, so malformed JSON can be
    tested) or ``TIMEOUT``. With ``respond`` the answer is computed from the prompt instead.
    When no answer is left, the fake acts as if the model could not be reached.
    """

    def __init__(
        self,
        answers: Iterable[dict[str, Any] | str] = (),
        respond: Callable[[str], dict[str, Any]] | None = None,
        retries: int = 1,
    ) -> None:
        """Keep the answers. The timeout is not used, because nothing is sent."""
        super().__init__(timeout_seconds=0, retries=retries)
        self._answers = list(answers)
        self._respond = respond
        self.prompts: list[str] = []

    def _send(self, prompt: str, schema: JsonSchema) -> str:
        self.prompts.append(prompt)
        if self._respond is not None:
            return json.dumps(self._respond(prompt))
        if not self._answers:
            raise LLMUnavailableError("no language model answer (the fake model has none left)")
        answer = self._answers.pop(0)
        if answer == TIMEOUT:
            raise LLMUnavailableError("the request timed out")
        return answer if isinstance(answer, str) else json.dumps(answer)
