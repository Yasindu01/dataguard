import pytest

from dataguard.adapters.llm.base import LLMUnavailableError
from dataguard.adapters.llm.fake import TIMEOUT, FakeLLM

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}


def test_answer_is_parsed_and_returned():
    llm = FakeLLM([{"answer": "ok"}])

    assert llm.ask_json("question", SCHEMA) == {"answer": "ok"}
    assert llm.prompts == ["question"]


def test_one_retry_after_malformed_json():
    llm = FakeLLM(["{not json", {"answer": "ok"}])

    assert llm.ask_json("question", SCHEMA) == {"answer": "ok"}
    assert len(llm.prompts) == 2


def test_one_retry_after_a_timeout():
    llm = FakeLLM([TIMEOUT, {"answer": "ok"}])

    assert llm.ask_json("question", SCHEMA) == {"answer": "ok"}


@pytest.mark.parametrize(
    "answers",
    [
        ["{not json", "{still not json"],
        [TIMEOUT, TIMEOUT],
        [{"wrong": 1}, {"answer": 5}],
        ["[1, 2]", "[]"],
    ],
)
def test_two_failures_become_one_error(answers):
    llm = FakeLLM(answers)

    with pytest.raises(LLMUnavailableError):
        llm.ask_json("question", SCHEMA)
    assert len(llm.prompts) == 2


def test_no_answer_left_means_unavailable():
    with pytest.raises(LLMUnavailableError, match="none left"):
        FakeLLM().ask_json("question", SCHEMA)


def test_answer_can_be_computed_from_the_prompt():
    llm = FakeLLM(respond=lambda prompt: {"answer": prompt.upper()})

    assert llm.ask_json("abc", SCHEMA) == {"answer": "ABC"}
