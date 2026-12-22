"""An assessment run and its life cycle.

Design pattern: State. Each state knows which states may come next, so an illegal step
(for example from Completed back to Validating) is refused in one place:

    Created → Mapping → Validating → Completed
       ↘          ↘            ↘
                 Failed
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

CREATED = "created"
MAPPING = "mapping"
VALIDATING = "validating"
COMPLETED = "completed"
FAILED = "failed"


class IllegalTransitionError(ValueError):
    """A run cannot move from its current state to the requested one."""


@dataclass(frozen=True)
class RunState:
    """One state of the life cycle and the states that may follow it."""

    name: str
    next_states: frozenset[str]

    def move_to(self, target: str) -> "RunState":
        """Return the next state, or refuse the step."""
        if target not in self.next_states:
            raise IllegalTransitionError(f"A run cannot go from '{self.name}' to '{target}'")
        return STATES[target]

    @property
    def is_final(self) -> bool:
        """True for Completed and Failed: nothing can follow them."""
        return not self.next_states


STATES = {
    CREATED: RunState(CREATED, frozenset({MAPPING, FAILED})),
    MAPPING: RunState(MAPPING, frozenset({VALIDATING, FAILED})),
    VALIDATING: RunState(VALIDATING, frozenset({COMPLETED, FAILED})),
    COMPLETED: RunState(COMPLETED, frozenset()),
    FAILED: RunState(FAILED, frozenset()),
}


@dataclass
class Run:
    """One assessment of a dataset with one confirmed mapping version."""

    id: str
    dataset_id: str
    mapping_version: int
    created_at: datetime
    status: str = CREATED
    finished_at: datetime | None = None
    error: str | None = None
    summary: dict[str, Any] | None = None
    dqv_turtle: str | None = None
    ontology_version: str | None = None
    created_by: str | None = None
    explanation: dict[str, Any] | None = None

    @property
    def state(self) -> RunState:
        """The state object of the current status."""
        return STATES[self.status]

    def move_to(self, target: str) -> None:
        """Change the status, if the current state allows it."""
        self.status = self.state.move_to(target).name

    def complete(self, summary: dict[str, Any], dqv_turtle: str, now: datetime) -> None:
        """Store the results and finish the run."""
        self.move_to(COMPLETED)
        self.summary = summary
        self.dqv_turtle = dqv_turtle
        self.finished_at = now

    def fail(self, error: str, now: datetime) -> None:
        """Record why the run stopped."""
        self.move_to(FAILED)
        self.error = error
        self.finished_at = now


@dataclass(frozen=True)
class RunInfo:
    """A short description of a run, for lists."""

    id: str
    dataset_id: str
    mapping_version: int
    status: str
    created_at: datetime
    finished_at: datetime | None
    error: str | None
    overall_score: float | None
    ontology_version: str | None
    created_by: str | None

    @classmethod
    def of(cls, run: Run) -> "RunInfo":
        """Describe a run without its large parts."""
        score = run.summary.get("overall_score") if run.summary else None
        return cls(
            run.id,
            run.dataset_id,
            run.mapping_version,
            run.status,
            run.created_at,
            run.finished_at,
            run.error,
            score,
            run.ontology_version,
            run.created_by,
        )
