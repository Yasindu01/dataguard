"""Adapter for the Gemini API, through the ``google-genai`` library."""

import httpx
from google import genai
from google.genai import errors, types

from dataguard.adapters.llm.base import JsonSchema, LLMClient, LLMUnavailableError


class GeminiClient(LLMClient):
    """Asks a Gemini model for JSON. Design pattern: Adapter.

    The model name comes from the settings, because model names change over time.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float,
        retries: int = 1,
        http_client: httpx.Client | None = None,
    ) -> None:
        """Create the client. ``http_client`` lets the tests answer without a network."""
        super().__init__(timeout_seconds, retries)
        self._model = model
        options = types.HttpOptions(timeout=int(timeout_seconds * 1000), httpx_client=http_client)
        self._client = genai.Client(api_key=api_key, http_options=options)

    def _send(self, prompt: str, schema: JsonSchema) -> str:
        """Ask for an answer in JSON that follows the schema. Temperature 0 keeps it stable."""
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=dict(schema),
            temperature=0,
        )
        try:
            response = self._client.models.generate_content(
                model=self._model, contents=prompt, config=config
            )
        except (errors.APIError, httpx.HTTPError) as error:
            raise LLMUnavailableError(f"Gemini: {error}") from error
        if not response.text:
            raise LLMUnavailableError("Gemini returned an empty answer")
        return response.text
