"""Adapter for Qwen models through the DashScope API, which works like the OpenAI API."""

import json

import httpx2
import openai

from dataguard.adapters.llm.base import JsonSchema, LLMClient, LLMUnavailableError


class QwenClient(LLMClient):
    """Asks a Qwen model for JSON. Design pattern: Adapter.

    DashScope accepts the OpenAI request format, so the ``openai`` client is used with the
    DashScope address. Its own retries are switched off: ``LLMClient`` does the retry.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float,
        retries: int = 1,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Create the client. ``http_client`` lets the tests answer without a network."""
        super().__init__(timeout_seconds, retries)
        self._model = model
        self._client = openai.OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_seconds,
            max_retries=0,
            http_client=http_client,
        )

    def _send(self, prompt: str, schema: JsonSchema) -> str:
        """Ask for a JSON object. The schema is written into the message as well.

        The JSON mode of this API only promises valid JSON, not the schema, so the schema is
        given in the instructions and checked afterwards by ``LLMClient``.
        """
        instructions = "Answer with one JSON object that follows this JSON schema:\n"
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": instructions + json.dumps(schema)},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
            )
        except openai.OpenAIError as error:
            raise LLMUnavailableError(f"Qwen: {error}") from error
        text = response.choices[0].message.content if response.choices else None
        if not text:
            raise LLMUnavailableError("Qwen returned an empty answer")
        return text
