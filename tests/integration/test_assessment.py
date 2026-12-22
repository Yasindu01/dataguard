"""The assessment, end to end on the example files."""

import json
from datetime import UTC, datetime

import pytest
from rdflib import Graph

from dataguard.domain.dataset import MappingVersion
from dataguard.domain.mapping import MappingError, mapping_from_dict
from dataguard.domain.run import COMPLETED, FAILED
from dataguard.repositories.database import open_database
from dataguard.repositories.run_repository import RunRepository
from dataguard.services.assessment import AssessmentService, RunNotFoundError
from dataguard.services.dqv import measurement_count
from dataguard.services.events import EventBus
from dataguard.services.validation import ValidationService
from tests.conftest import FIXTURES_DIR, load_mapping, load_tables


def make_service(ontology_service, tmp_path, weights=None, events=None) -> AssessmentService:
    runs = RunRepository(open_database(tmp_path / "runs.db"))
    return AssessmentService(
        ontology_service,
        ValidationService(ontology_service),
        runs,
        events or EventBus(),
        weights or {},
    )


def version(mapping) -> MappingVersion:
    return MappingVersion("d1", 1, mapping, datetime(2026, 1, 1, tzinfo=UTC))


def assess(service, mapping_file: str):
    mapping = load_mapping(mapping_file)
    return service.assess("d1", load_tables(mapping), version(mapping))


@pytest.fixture(scope="module")
def dirty(ontology_service, tmp_path_factory):
    service = make_service(ontology_service, tmp_path_factory.mktemp("dirty"))
    return assess(service, "mapping_synthetic.json")


def by_id(summary, key, name):
    return {item[name]: item for item in summary[key]}


def test_dirty_files_fail_both_profiles_with_the_right_blocking_constraints(dirty):
    verdicts = by_id(dirty.summary, "verdicts", "profile")

    delivery = verdicts["DeliveryPerformanceAnalysis"]
    assert delivery["verdict"] == "FAIL"
    assert [(b["constraint_id"], b["count"]) for b in delivery["blocking"]] == [
        ("C1", 1),
        ("C4", 2),
        ("C7", 1),
        ("C11", 1),
        ("C12", 1),
    ]
    revenue = verdicts["RevenueReporting"]
    assert revenue["verdict"] == "FAIL"
    assert [(b["constraint_id"], b["count"]) for b in revenue["blocking"]] == [
        ("C1", 1),
        ("C3", 1),
        ("C5", 2),
        ("C6", 2),
        ("C8", 2),
    ]


def test_pass_rates_by_hand(dirty):
    constraints = by_id(dirty.summary, "constraints", "constraint_id")

    # 33 order items, of which 2 have a price that is not above 0.
    assert (constraints["C5"]["checked"], constraints["C5"]["failing"]) == (33, 2)
    assert constraints["C5"]["pass_rate"] == pytest.approx(31 / 33)
    # The return is excepted from C6, so only 32 items are checked.
    assert constraints["C6"]["checked"] == 32
    # Every one of the 21 deliveries is checked by C10, and 2 are late.
    assert constraints["C10"]["pass_rate"] == pytest.approx(19 / 21)


def test_dimension_scores_by_hand(dirty):
    dimensions = by_id(dirty.summary, "dimensions", "dimension")

    completeness = (20 / 21 + 19 / 21 + 20 / 21) / 3  # C1, C2, C3
    accuracy = (
        19 / 21 + 31 / 33 + 30 / 32 + 31 / 33 + 20 / 21 + 20 / 21
    ) / 6  # C4–C6, C9, C11, C12
    assert dimensions["Completeness"]["score"] == pytest.approx(completeness)
    assert dimensions["Accuracy"]["score"] == pytest.approx(accuracy)
    assert dimensions["Accuracy"]["violations"] == 10
    scores = [d["score"] for d in dirty.summary["dimensions"]]
    assert dirty.summary["overall_score"] == pytest.approx(sum(scores) / len(scores))


def test_constraint_weights_change_the_dimension_score(ontology_service, tmp_path):
    service = make_service(ontology_service, tmp_path, weights={"C2": 2})

    run = assess(service, "mapping_synthetic.json")

    completeness = by_id(run.summary, "dimensions", "dimension")["Completeness"]["score"]
    assert completeness == pytest.approx((20 / 21 + 2 * 19 / 21 + 20 / 21) / 4)


def test_every_violation_counts_in_the_dimension_of_its_constraint(dirty):
    dimension_of = {c["constraint_id"]: c["dimension"] for c in dirty.summary["constraints"]}

    assert all(
        v["dimension"] == dimension_of[v["constraint_id"]] for v in dirty.summary["violations"]
    )
    total = sum(d["violations"] for d in dirty.summary["dimensions"])
    assert total == len(dirty.summary["violations"]) == 19


def test_dqv_has_one_measurement_per_constraint_and_per_dimension(dirty):
    graph = Graph().parse(data=dirty.dqv_turtle, format="turtle")

    assert measurement_count(graph) == 12 + 5


def test_clean_files_pass_both_profiles(ontology_service, tmp_path):
    run = assess(make_service(ontology_service, tmp_path), "mapping_synthetic_clean.json")

    assert {v["profile"]: v["verdict"] for v in run.summary["verdicts"]} == {
        "DeliveryPerformanceAnalysis": "PASS",
        "RevenueReporting": "PASS",
    }
    assert run.summary["overall_score"] == 1.0


def without_deliveries() -> dict:
    data = json.loads((FIXTURES_DIR / "mapping_synthetic_clean.json").read_text(encoding="utf-8"))
    for file in data["files"]:
        removed = {
            e["name"] for e in file["entities"] if e["target_class"] == "schema:ParcelDelivery"
        }
        file["entities"] = [e for e in file["entities"] if e["name"] not in removed]
        for entity in file["entities"]:
            links = entity.get("links", [])
            entity["links"] = [link for link in links if link["entity"] not in removed]
    return data


def test_without_delivery_columns_the_delivery_profile_is_not_assessable(
    ontology_service, tmp_path
):
    mapping = mapping_from_dict(without_deliveries())
    service = make_service(ontology_service, tmp_path)

    run = service.assess(
        "d1", load_tables(load_mapping("mapping_synthetic_clean.json")), version(mapping)
    )

    verdicts = by_id(run.summary, "verdicts", "profile")
    delivery = verdicts["DeliveryPerformanceAnalysis"]
    assert delivery["verdict"] == "NOT ASSESSABLE"
    assert delivery["missing"] == ["dg:deliveredDate", "schema:expectedArrivalUntil"]
    assert verdicts["RevenueReporting"]["verdict"] == "PASS"
    c7 = by_id(run.summary, "constraints", "constraint_id")["C7"]
    assert c7["pass_rate"] is None
    assert "without order delivery" in run.summary["coverage"]["description"]


def test_coverage_is_described_with_ontology_terms(dirty):
    coverage = dirty.summary["coverage"]

    assert coverage["description"] == (
        "order data with customer, order delivery, order status, ordered item and payment "
        "method data, without seller data"
    )
    assert "schema:ParcelDelivery" in coverage["classes"]
    assert "dg:ReturnItem" in coverage["classes"]  # found by reasoning
    assert "dg:sourceRow" not in coverage["properties"]


def test_each_stage_publishes_started_and_finished_events(ontology_service, tmp_path):
    events = []
    bus = EventBus()
    bus.subscribe(events.append)

    assess(make_service(ontology_service, tmp_path, events=bus), "mapping_synthetic_clean.json")

    stages = ["lift", "infer", "validate", "dimensions", "metrics", "categorise", "verdicts", "dqv"]
    assert [(e.stage, e.kind) for e in events] == [
        (stage, kind) for stage in stages for kind in ("started", "finished")
    ]


def test_run_is_saved_completed_and_can_be_listed_and_deleted(ontology_service, tmp_path):
    service = make_service(ontology_service, tmp_path)

    run = assess(service, "mapping_synthetic_clean.json")

    saved = service.get_run(run.id)
    assert saved.status == COMPLETED
    assert saved.ontology_version == ontology_service.version
    assert saved.summary == run.summary
    assert [r.id for r in service.list_runs()] == [run.id]
    service.delete_run(run.id)
    with pytest.raises(RunNotFoundError):
        service.get_run(run.id)


def test_a_failure_is_saved_as_a_failed_run(ontology_service, tmp_path):
    events = []
    bus = EventBus()
    bus.subscribe(events.append)
    service = make_service(ontology_service, tmp_path, events=bus)
    mapping = load_mapping("mapping_synthetic.json")

    with pytest.raises(MappingError):
        service.assess("d1", {}, version(mapping))

    failed = service.list_runs()[0]
    assert failed.status == FAILED
    assert failed.error.startswith("lift:")
    assert (events[-1].stage, events[-1].kind) == ("lift", "failed")
