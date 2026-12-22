"""Measures DataGuard on two public datasets and writes the results as JSON.

    python scripts/evaluate.py match                     # proposals, without a language model
    python scripts/evaluate.py match --llm               # proposals, with Gemini
    python scripts/evaluate.py assess olist              # the full dataset
    python scripts/evaluate.py assess olist --orders 10000
    python scripts/evaluate.py explain --llm --times 5   # on the assessments made before

The data must be in ``data/olist`` (from Kaggle) and ``data/online_retail`` (from
``scripts/download_online_retail.py``). The results go to ``data/evaluation``. With ``--llm``
only ``GEMINI_API_KEY`` and ``GEMINI_MODEL`` are read, from the environment or ``.env``. The
key is never printed or saved.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from dotenv import dotenv_values

from dataguard.adapters.embeddings.factory import create_embedding_model
from dataguard.adapters.llm.factory import create_llm_client
from dataguard.config import Settings, load_settings
from dataguard.domain.dataset import MappingVersion
from dataguard.domain.mapping import DatasetMapping, mapping_from_dict
from dataguard.repositories.database import open_database
from dataguard.repositories.run_repository import RunRepository
from dataguard.services.assessment import AssessmentService
from dataguard.services.csv_reader import read_csv
from dataguard.services.events import EventBus, StageEvent
from dataguard.services.explanations.service import ExplanationService
from dataguard.services.matching.evaluation import compare_columns
from dataguard.services.matching.service import MatchingService
from dataguard.services.ontology_service import OntologyService
from dataguard.services.validation import ValidationService

DATA = {
    "olist": [
        Path(f"data/olist/olist_{name}_dataset.csv")
        for name in ("orders", "order_items", "customers", "order_payments")
    ],
    "online_retail": [Path("data/online_retail/online_retail.csv")],
}
GROUND_TRUTH = Path("tests/fixtures/ground_truth")
RESULTS = Path("data/evaluation")
SAMPLE_SEED = 1

Tables = dict[str, pd.DataFrame]


def load_tables(dataset: str) -> Tables:
    """Read the CSV files of a dataset."""
    return {path.name: read_csv(path) for path in DATA[dataset]}


def load_reference(dataset: str) -> DatasetMapping:
    """Read the mapping written by hand."""
    text = (GROUND_TRUTH / f"{dataset}.json").read_text(encoding="utf-8")
    return mapping_from_dict(json.loads(text))


def sample_orders(tables: Tables, order_count: int) -> Tables:
    """Take random orders with everything that belongs to them. The seed is fixed."""
    if "online_retail.csv" in tables:
        lines = tables["online_retail.csv"]
        numbers = pd.Series(lines["InvoiceNo"].unique()).sample(
            order_count, random_state=SAMPLE_SEED
        )
        return {"online_retail.csv": lines[lines["InvoiceNo"].isin(numbers)]}
    orders = tables["olist_orders_dataset.csv"].sample(order_count, random_state=SAMPLE_SEED)
    sample = {"olist_orders_dataset.csv": orders}
    for name, key in (
        ("olist_order_items_dataset.csv", "order_id"),
        ("olist_customers_dataset.csv", "customer_id"),
        ("olist_order_payments_dataset.csv", "order_id"),
    ):
        sample[name] = tables[name][tables[name][key].isin(orders[key])]
    return sample


def settings_for(use_llm: bool) -> Settings:
    """The default settings, so that a result does not depend on a local configuration."""
    if not use_llm:
        return load_settings({})
    names = ("GEMINI_API_KEY", "GEMINI_MODEL")
    stored = {**dotenv_values(".env"), **os.environ}
    env = {name: value for name in names if (value := stored.get(name))}
    return load_settings({**env, "DATAGUARD_LLM_PROVIDER": "gemini"})


def match(dataset: str, use_llm: bool) -> dict:
    """Propose a mapping and compare every column with the reference."""
    settings = settings_for(use_llm)
    service = MatchingService(
        OntologyService(settings.ontology_dir),
        create_embedding_model(settings),
        create_llm_client(settings),
        settings.matching,
    )
    tables = load_tables(dataset)
    start = time.perf_counter()
    proposal = service.propose(tables)
    seconds = time.perf_counter() - start
    columns = compare_columns(proposal, load_reference(dataset))
    mapped = [c for c in columns if c.expected is not None]
    return {
        "model": settings.gemini_model if use_llm else None,
        "seconds": round(seconds, 1),
        "main_classes": {f.file: f.main_class for f in proposal.files},
        "llm_notes": dict(proposal.llm_notes) if use_llm else {},
        "columns": len(columns),
        "correct": sum(c.correct for c in columns),
        "columns_with_a_concept": len(mapped),
        "correct_with_a_concept": sum(c.correct for c in mapped),
        "needs_review": sum(c.needs_review for c in columns),
        "wrong_without_review": [
            f"{c.file}/{c.column}" for c in columns if not c.correct and not c.needs_review
        ],
        "details": [
            {
                "column": f"{c.file}/{c.column}",
                "expected": c.expected,
                "found": c.found,
                "correct": c.correct,
                "needs_review": c.needs_review,
            }
            for c in columns
        ],
    }


def assess(dataset: str, order_count: int | None, runs: RunRepository) -> dict:
    """Assess with the reference mapping and measure every stage."""
    settings = settings_for(False)
    start = time.perf_counter()
    tables = load_tables(dataset)
    read_seconds = time.perf_counter() - start
    if order_count is not None:
        tables = sample_orders(tables, order_count)

    started: dict[str, float] = {}
    seconds: dict[str, float] = {}

    def measure(event: StageEvent) -> None:
        if event.kind == "started":
            started[event.stage] = time.perf_counter()
        else:
            seconds[event.stage] = round(time.perf_counter() - started[event.stage], 1)
        print(f"{event.stage} {event.kind} {seconds.get(event.stage, '')}", flush=True)

    events = EventBus()
    events.subscribe(measure)
    ontology = OntologyService(settings.ontology_dir)
    service = AssessmentService(ontology, ValidationService(ontology), runs, events, {})
    version = MappingVersion(dataset, 1, load_reference(dataset), datetime.now(UTC))
    start = time.perf_counter()
    run = service.assess(dataset, tables, version)
    total = time.perf_counter() - start
    summary = run.summary or {}
    return {
        "run": run.id,
        "rows": {name: len(table) for name, table in tables.items()},
        "ontology_version": run.ontology_version,
        "seconds_reading_all_files": round(read_seconds, 1),
        "seconds_total": round(total, 1),
        "seconds_per_stage": seconds,
        "overall_score": summary["overall_score"],
        "dimensions": {d["dimension"]: d["score"] for d in summary["dimensions"]},
        "constraints": {
            c["constraint_id"]: {k: c[k] for k in ("checked", "failing", "results", "missing")}
            for c in summary["constraints"]
        },
        "verdicts": {v["label"]: v for v in summary["verdicts"]},
        "coverage": summary["coverage"]["description"],
        "unresolved_links": len(summary["unresolved_links"]),
    }


def explain(run_id: str, times: int, use_llm: bool, runs: RunRepository) -> dict:
    """Ask for an explanation several times and count how often the model was accepted."""
    settings = settings_for(use_llm)
    service = ExplanationService(
        OntologyService(settings.ontology_dir),
        create_llm_client(settings),
        runs,
        settings.explanation_rounds,
    )
    answers = [service.explain(run_id, "evaluation").explanation or {} for _ in range(times)]
    return {
        "model": settings.gemini_model if use_llm else None,
        "source": dict(Counter(a["source"] for a in answers)),
        "rounds": [a["rounds"] for a in answers],
        "refusals": [a["refusals"] for a in answers],
        "last_text": [s["text"] for s in answers[-1]["sentences"]],
    }


def save(name: str, result: dict) -> None:
    """Write one result and print it."""
    text = json.dumps(result, indent=2, ensure_ascii=False)
    (RESULTS / f"{name}.json").write_text(text, encoding="utf-8")
    print(f"== {name}\n{text}")


def main() -> int:
    """Run one part of the evaluation."""
    parser = argparse.ArgumentParser(description="Evaluate DataGuard on public data")
    parser.add_argument("part", choices=("match", "assess", "explain"))
    parser.add_argument("dataset", nargs="?", choices=sorted(DATA))
    parser.add_argument("--orders", type=int, help="use a random sample of this many orders")
    parser.add_argument("--llm", action="store_true", help="use Gemini")
    parser.add_argument("--times", type=int, default=5, help="explanations per assessment")
    options = parser.parse_args()

    datasets = [options.dataset] if options.dataset else sorted(DATA)
    missing = [str(path) for name in datasets for path in DATA[name] if not path.exists()]
    if missing:
        print(f"Missing files: {', '.join(missing)}. docs/evaluation.md says where to get them.")
        return 1
    if options.llm and not settings_for(True).gemini_api_key:
        print("GEMINI_API_KEY is not set, so only the runs without --llm are possible.")
        return 1

    RESULTS.mkdir(parents=True, exist_ok=True)
    runs = RunRepository(open_database(RESULTS / "runs.db"))
    suffix = "with_llm" if options.llm else "without_llm"
    for dataset in datasets:
        if options.part == "match":
            save(f"match_{dataset}_{suffix}", match(dataset, options.llm))
        elif options.part == "assess":
            size = options.orders or "full"
            save(f"assess_{dataset}_{size}", assess(dataset, options.orders, runs))
        else:
            for file in sorted(RESULTS.glob(f"assess_{dataset}_*.json")):
                run_id = json.loads(file.read_text(encoding="utf-8"))["run"]
                name = file.stem.replace("assess", "explain") + f"_{suffix}"
                save(name, explain(run_id, options.times, options.llm, runs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
