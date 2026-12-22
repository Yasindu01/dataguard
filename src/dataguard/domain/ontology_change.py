"""A proposed change of the ontology and its life cycle.

Design pattern: State. Each state knows which states may follow it, so an illegal step is
refused in one place::

    Proposed → Verifying → Verified ──(curator)──→ Approved → Published
                    ↘           ↘                      ↘
                     Rejected    Rejected (curator)     Rejected (checks fail at publishing)

A change is published only from Approved, and it can only become Approved from Verified:
nothing reaches the ontology without both the symbolic checks and a curator.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

PROPOSED = "proposed"
VERIFYING = "verifying"
VERIFIED = "verified"
REJECTED = "rejected"
APPROVED = "approved"
PUBLISHED = "published"

QUESTION_TRIGGER = "competency_question"
COLUMN_TRIGGER = "unmapped_column"


class IllegalChangeTransitionError(ValueError):
    """A change cannot move from its current state to the requested one."""


@dataclass(frozen=True)
class ChangeState:
    """One state of the life cycle and the states that may follow it."""

    name: str
    next_states: frozenset[str]

    def move_to(self, target: str) -> "ChangeState":
        """Return the next state, or refuse the step."""
        if target not in self.next_states:
            raise IllegalChangeTransitionError(
                f"An ontology change cannot go from '{self.name}' to '{target}'"
            )
        return CHANGE_STATES[target]


CHANGE_STATES = {
    PROPOSED: ChangeState(PROPOSED, frozenset({VERIFYING})),
    VERIFYING: ChangeState(VERIFYING, frozenset({VERIFIED, REJECTED})),
    VERIFIED: ChangeState(VERIFIED, frozenset({APPROVED, REJECTED})),
    APPROVED: ChangeState(APPROVED, frozenset({PUBLISHED, REJECTED})),
    REJECTED: ChangeState(REJECTED, frozenset()),
    PUBLISHED: ChangeState(PUBLISHED, frozenset()),
}


@dataclass(frozen=True)
class CheckResult:
    """The result of one symbolic check of a proposal."""

    name: str
    passed: bool
    messages: tuple[str, ...] = ()


@dataclass(frozen=True)
class Proposal:
    """What the language model proposed, in the fixed answer schema."""

    turtle: str
    sparql: str
    positive_example: str
    negative_example: str
    rationale: str


@dataclass(frozen=True)
class Round:
    """One proposal and its checks. Round 1 is the first proposal; later rounds are repairs.

    ``error`` is set when the model gave no usable answer, so there was nothing to check.
    """

    number: int
    proposal: Proposal | None
    checks: tuple[CheckResult, ...] = ()
    error: str | None = None

    @property
    def passed(self) -> bool:
        """True when there is a proposal and every check passed."""
        return self.proposal is not None and all(check.passed for check in self.checks)

    def failures(self) -> list[str]:
        """Every reason why this round did not pass, as readable lines."""
        if self.error is not None:
            return [f"round {self.number}: {self.error}"]
        return [
            f"round {self.number}, {check.name}: {message}"
            for check in self.checks
            if not check.passed
            for message in check.messages
        ]


@dataclass
class OntologyChange:
    """A request for a new concept or rule, the rounds of the loop, and the curator's decision.

    ``question`` is the competency question in plain English, and ``note`` the curator's
    extra words (for the column trigger: which column it is about).
    """

    id: str
    question: str
    note: str
    trigger: str
    created_by: str
    created_at: datetime
    status: str = PROPOSED
    rounds: list[Round] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    approved_by: str | None = None
    approved_at: datetime | None = None
    published_version: int | None = None

    @property
    def state(self) -> ChangeState:
        """The state object of the current status."""
        return CHANGE_STATES[self.status]

    def move_to(self, target: str) -> None:
        """Change the status, if the current state allows it."""
        self.status = self.state.move_to(target).name

    @property
    def proposal(self) -> Proposal | None:
        """The proposal of the last round: the one the curator reviews."""
        return self.rounds[-1].proposal if self.rounds else None

    def reject(self, reasons: list[str]) -> None:
        """Move to Rejected and keep every reason."""
        self.move_to(REJECTED)
        self.reasons.extend(reasons)

    def approve(self, curator: str, now: datetime) -> None:
        """Record the curator's approval of a verified change."""
        self.move_to(APPROVED)
        self.approved_by = curator
        self.approved_at = now


def rounds_to_json(rounds: list[Round]) -> list[dict[str, Any]]:
    """Write the rounds as plain values for the database."""
    return [
        {
            "number": r.number,
            "proposal": None if r.proposal is None else r.proposal.__dict__.copy(),
            "checks": [
                {"name": c.name, "passed": c.passed, "messages": list(c.messages)} for c in r.checks
            ],
            "error": r.error,
        }
        for r in rounds
    ]


def rounds_from_json(data: list[dict[str, Any]]) -> list[Round]:
    """Read the rounds written by ``rounds_to_json``."""
    return [
        Round(
            number=r["number"],
            proposal=None if r["proposal"] is None else Proposal(**r["proposal"]),
            checks=tuple(
                CheckResult(c["name"], c["passed"], tuple(c["messages"])) for c in r["checks"]
            ),
            error=r["error"],
        )
        for r in data
    ]
