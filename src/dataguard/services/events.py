"""Progress events of the assessment pipeline.

Design pattern: Observer. The pipeline publishes an event when a stage starts or finishes,
without knowing who listens. For now a logger listens; a user interface can subscribe later.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

logger = logging.getLogger(__name__)

STARTED = "started"
FINISHED = "finished"
FAILED = "failed"


@dataclass(frozen=True)
class StageEvent:
    """One stage of one run has started, finished or failed."""

    run_id: str
    stage: str
    kind: str
    time: datetime


Listener = Callable[[StageEvent], None]


class EventBus:
    """Sends every published event to every subscribed listener."""

    def __init__(self) -> None:
        """Start without listeners."""
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> None:
        """Add a listener."""
        self._listeners.append(listener)

    def publish(self, run_id: str, stage: str, kind: str) -> None:
        """Send an event. A failing listener is logged and never stops the pipeline."""
        event = StageEvent(run_id, stage, kind, datetime.now(UTC))
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("A listener failed on %s", event)


def log_event(event: StageEvent) -> None:
    """A listener that writes the event to the log."""
    logger.info("run %s: %s %s", event.run_id, event.stage, event.kind)
