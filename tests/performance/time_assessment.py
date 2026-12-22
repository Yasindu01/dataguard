"""Measures the time of a full assessment on a generated dataset.

Run ``python -m tests.performance.time_assessment 10000``. It uses the same generated orders
as ``time_validation`` and a temporary database, and prints the time of each stage.
"""

import json
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dataguard.domain.dataset import MappingVersion
from dataguard.domain.mapping import mapping_from_dict
from dataguard.domain.run import Run
from dataguard.repositories.database import open_database
from dataguard.repositories.run_repository import RunRepository
from dataguard.services.assessment import AssessmentService
from dataguard.services.events import EventBus, StageEvent
from dataguard.services.ontology_service import OntologyService
from dataguard.services.validation import ValidationService
from tests.conftest import FIXTURES_DIR, ONTOLOGY_DIR
from tests.performance.time_validation import generate_tables


@dataclass(frozen=True)
class Measurement:
    """A completed run and how long it took."""

    run: Run
    rows: int
    seconds: float
    stage_seconds: dict[str, float]


def assess_generated_orders(order_count: int) -> Measurement:
    """Generate orders, assess them, and measure the total time and the time of each stage."""
    tables = generate_tables(order_count)
    mapping_file = FIXTURES_DIR / "mapping_synthetic.json"
    mapping = mapping_from_dict(json.loads(mapping_file.read_text(encoding="utf-8")))
    ontology = OntologyService(ONTOLOGY_DIR)

    started: dict[str, float] = {}
    stage_seconds: dict[str, float] = {}

    def measure(event: StageEvent) -> None:
        if event.kind == "started":
            started[event.stage] = time.perf_counter()
        elif event.kind == "finished":
            stage_seconds[event.stage] = round(time.perf_counter() - started[event.stage], 1)

    events = EventBus()
    events.subscribe(measure)
    # Windows cannot delete the database file while it is open, so a failed cleanup is ignored.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        runs = RunRepository(open_database(Path(folder) / "runs.db"))
        service = AssessmentService(ontology, ValidationService(ontology), runs, events, {})
        version = MappingVersion("generated", 1, mapping, datetime.now(UTC))

        start = time.perf_counter()
        run = service.assess("generated", tables, version)
        seconds = time.perf_counter() - start

    return Measurement(run, sum(len(table) for table in tables.values()), seconds, stage_seconds)


def main() -> None:
    """Print the total time and the time of each stage."""
    result = assess_generated_orders(int(sys.argv[1]))
    violations = len((result.run.summary or {})["violations"])
    print(f"{result.rows} rows, {violations} violations, {result.seconds:.1f} seconds")
    print(", ".join(f"{stage} {value:.1f} s" for stage, value in result.stage_seconds.items()))


if __name__ == "__main__":
    main()
