"""Sends one tiny prompt to the configured provider and prints the result.

For a manual check of the keys and the model name on a developer machine:

    python -m dataguard.adapters.llm.check

It sends no data, only a fixed question. It is never run by the tests or by CI.
"""

import sys

from dataguard.adapters.llm.base import LLMUnavailableError
from dataguard.adapters.llm.factory import LLMConfigurationError, create_llm_client
from dataguard.config import load_settings

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}
PROMPT = 'Reply with the JSON object {"answer": "ok"}.'


def main() -> int:
    """Return 0 when the provider answered with valid JSON, 1 otherwise."""
    settings = load_settings()
    try:
        client = create_llm_client(settings)
        answer = client.ask_json(PROMPT, SCHEMA)
    except (LLMConfigurationError, LLMUnavailableError) as error:
        print(f"{settings.llm_provider}: FAILED: {error}")
        return 1
    print(f"{settings.llm_provider}: OK, answer = {answer}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
