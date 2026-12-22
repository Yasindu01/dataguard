import pytest

from dataguard.adapters.llm.check import main
from dataguard.adapters.llm.factory import LLMConfigurationError, create_llm_client
from dataguard.adapters.llm.fake import FakeLLM
from dataguard.adapters.llm.gemini import GeminiClient
from dataguard.adapters.llm.qwen import QwenClient
from dataguard.config import load_settings


def test_fake_is_the_default():
    assert isinstance(create_llm_client(load_settings({})), FakeLLM)


def test_gemini_needs_a_key_and_a_model():
    env = {"DATAGUARD_LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "k"}

    with pytest.raises(LLMConfigurationError, match="GEMINI_MODEL"):
        create_llm_client(load_settings(env))

    client = create_llm_client(load_settings({**env, "GEMINI_MODEL": "m"}))
    assert isinstance(client, GeminiClient)


def test_qwen_needs_a_key_an_address_and_a_model():
    env = {"DATAGUARD_LLM_PROVIDER": "qwen", "DASHSCOPE_API_KEY": "k", "QWEN_MODEL": "m"}

    settings = load_settings({**env, "DASHSCOPE_BASE_URL": "https://x.test"})
    assert isinstance(create_llm_client(settings), QwenClient)
    with pytest.raises(LLMConfigurationError, match="DASHSCOPE_BASE_URL"):
        create_llm_client(load_settings(env))


def test_unknown_provider_is_refused():
    with pytest.raises(LLMConfigurationError, match="Unknown"):
        create_llm_client(load_settings({"DATAGUARD_LLM_PROVIDER": "other"}))


def test_check_command_reports_a_failure_without_sending_anything(monkeypatch, capsys):
    monkeypatch.setenv("DATAGUARD_LLM_PROVIDER", "fake")

    assert main() == 1
    assert "FAILED" in capsys.readouterr().out
