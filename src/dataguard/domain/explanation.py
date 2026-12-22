"""A plain-language explanation of an assessment."""

from dataclasses import dataclass
from datetime import datetime

MODEL = "model"
TEMPLATE = "template"


@dataclass(frozen=True)
class Fact:
    """One true statement about a report, made from its stored results.

    A ``required`` fact may not be left out of an explanation.
    """

    id: str
    text: str
    required: bool = False


@dataclass(frozen=True)
class Sentence:
    """One sentence of an explanation and the single fact it is about."""

    fact: str
    text: str


@dataclass(frozen=True)
class Explanation:
    """The accepted sentences, and how they were made.

    ``source`` is ``model`` or ``template``. ``refusals`` lists why earlier rounds were refused;
    the refused sentences themselves are not kept.
    """

    sentences: tuple[Sentence, ...]
    source: str
    rounds: int
    refusals: tuple[str, ...]
    created_at: datetime
    created_by: str
