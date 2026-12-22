"""Chooses the language model adapter named in the settings.

Design pattern: Factory. The rest of the application asks for an ``LLMClient`` and does not
know which provider is behind it.
"""

from dataguard.adapters.llm.base import LLMClient
from dataguard.adapters.llm.fake import FakeLLM
from dataguard.config import Settings


class LLMConfigurationError(ValueError):
    """The settings do not describe a usable provider."""


def create_llm_client(settings: Settings) -> LLMClient:
    """Return the adapter for ``DATAGUARD_LLM_PROVIDER``: ``fake``, ``gemini`` or ``qwen``.

    The fake has no answers, so the matching runs with embeddings only. It is not retried,
    because asking again cannot help.
    """
    provider = settings.llm_provider
    if provider == "fake":
        return FakeLLM(retries=0)
    if provider == "gemini":
        from dataguard.adapters.llm.gemini import GeminiClient

        return GeminiClient(
            _required(settings.gemini_api_key, "GEMINI_API_KEY"),
            _required(settings.gemini_model, "GEMINI_MODEL"),
            settings.llm_timeout_seconds,
        )
    if provider == "qwen":
        from dataguard.adapters.llm.qwen import QwenClient

        return QwenClient(
            _required(settings.dashscope_api_key, "DASHSCOPE_API_KEY"),
            _required(settings.dashscope_base_url, "DASHSCOPE_BASE_URL"),
            _required(settings.qwen_model, "QWEN_MODEL"),
            settings.llm_timeout_seconds,
        )
    raise LLMConfigurationError(f"Unknown LLM provider '{provider}': use fake, gemini or qwen")


def _required(value: str | None, name: str) -> str:
    if not value:
        raise LLMConfigurationError(f"{name} is not set")
    return value
