"""Stage 2: what the language model is asked, and the fixed form of its answer."""

from collections.abc import Sequence
from typing import Any

from dataguard.adapters.llm.prompt_builder import render_explanation_prompt
from dataguard.domain.explanation import Fact, Sentence

MAX_SENTENCES = 12

TASK = (
    "Explain the result of a data quality assessment to a person who does not know the "
    "technical terms. Write a short summary in simple English. Use only the given facts."
)

RULES = (
    "Each sentence is about exactly one fact; give the id of that fact.",
    "Use every fact that is marked as required. Choose the most useful of the others.",
    "Copy numbers, rule names, column names and verdicts exactly. Do not round or calculate.",
    "Repeat a verdict with its own word: PASS, WARN, FAIL or NOT ASSESSABLE.",
    "Do not use negations, quantities (all, most, some) or judgements (suitable, reliable, "
    "correct) unless the fact uses the same word.",
    f"Write at most {MAX_SENTENCES} sentences, in plain text without Markdown or links.",
)

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_SENTENCES,
            "items": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string"},
                    "text": {"type": "string", "minLength": 1, "maxLength": 400},
                },
                "required": ["fact", "text"],
            },
        }
    },
    "required": ["sentences"],
}


def build_prompt(
    facts: Sequence[Fact], previous: Sequence[Sentence] = (), problems: Sequence[str] = ()
) -> str:
    """Return the prompt. A repair round adds the refused answer and the problems found."""
    previous_round = None
    if previous:
        previous_round = {
            "answer": [{"fact": s.fact, "text": s.text} for s in previous],
            "problems": list(problems),
        }
    shown = [{"id": f.id, "text": f.text, "required": f.required} for f in facts]
    return render_explanation_prompt(TASK, shown, RULES, previous_round)


def read_answer(answer: dict[str, Any]) -> tuple[Sentence, ...]:
    """Turn the checked JSON answer into sentences."""
    return tuple(
        Sentence(item["fact"].strip(), " ".join(item["text"].split()))
        for item in answer["sentences"]
    )
