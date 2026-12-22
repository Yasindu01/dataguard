"""The explanation loop with a fake model."""

import json
from datetime import UTC, datetime

import pytest

from dataguard.adapters.llm.fake import TIMEOUT, FakeLLM
from dataguard.domain.dataset import Dataset
from dataguard.domain.run import COMPLETED, Run
from dataguard.repositories.database import open_database
from dataguard.repositories.dataset_repository import DatasetRepository
from dataguard.repositories.run_repository import RunRepository
from dataguard.services.assessment import RunNotFoundError
from dataguard.services.explanations.service import ExplanationService
from dataguard.services.report import RunNotCompletedError, render_html
from tests.unit.explanations.test_grounding import DELIVERY, REVENUE, SCORE, SUMMARY

NOW = datetime(2026, 1, 1, tzinfo=UTC)
FULL_SUMMARY = {
    **SUMMARY,
    "ontology_version": "1",
    "violations": [],
    "unresolved_links": [],
    "constraints": [
        {**c, "dimension": "Accuracy", "severity": "Warning", "failing": 1, "pass_rate": 0.5}
        for c in SUMMARY["constraints"]
    ],
}


def answer(*sentences):
    return {"sentences": [{"fact": fact, "text": text} for fact, text in sentences]}


GOOD = answer(
    (SCORE, "The data scores 92.7%."),
    (REVENUE, "Revenue reporting gets FAIL because of rule C5."),
    (DELIVERY, "Delivery performance analysis gets PASS."),
)
WRONG_NUMBER = answer((SCORE, "The data scores 99%."), *[(REVENUE, "x"), (DELIVERY, "y")])


@pytest.fixture
def runs(tmp_path):
    sessions = open_database(tmp_path / "test.db")
    DatasetRepository(sessions).add(Dataset("d1", "shop", (), NOW))
    repository = RunRepository(sessions)
    repository.add(Run("r1", "d1", 1, NOW, status=COMPLETED, summary=FULL_SUMMARY))
    repository.add(Run("r2", "d1", 1, NOW))
    return repository


@pytest.fixture
def explain(ontology_service, runs):
    def run(*answers, rounds=3):
        llm = FakeLLM(answers, retries=0)
        ExplanationService(ontology_service, llm, runs, rounds).explain("r1", "ann")
        return runs.get("r1").explanation, llm

    return run


def test_a_grounded_answer_is_stored_with_the_run(explain):
    explanation, llm = explain(GOOD)

    assert explanation["source"] == "model"
    assert explanation["rounds"] == 1
    assert explanation["refusals"] == []
    assert explanation["created_by"] == "ann"
    assert explanation["sentences"][0] == {"fact": SCORE, "text": "The data scores 92.7%."}
    prompt = json.loads(llm.prompts[0])
    assert prompt["facts"][0]["required"] is True
    assert "previous_round" not in prompt


def test_a_refused_answer_is_repaired_in_round_2(explain):
    explanation, llm = explain(WRONG_NUMBER, GOOD)

    assert (explanation["source"], explanation["rounds"]) == ("model", 2)
    assert "round 1, numbers: sentence 1: the number 99% is not in F1" in explanation["refusals"]
    previous = json.loads(llm.prompts[1])["previous_round"]
    assert previous["answer"][0]["text"] == "The data scores 99%."
    assert "numbers: sentence 1: the number 99% is not in F1" in previous["problems"]


def test_the_template_is_used_after_the_last_round(explain):
    explanation, llm = explain(WRONG_NUMBER, WRONG_NUMBER, GOOD, rounds=2)

    assert (explanation["source"], explanation["rounds"]) == ("template", 2)
    assert explanation["sentences"][0]["text"] == "The overall score is 92.7%."
    assert len(llm.prompts) == 2
    assert "The data scores 99%." not in json.dumps(explanation)


@pytest.mark.parametrize("bad", [TIMEOUT, "this is not JSON", {"sentences": []}])
def test_without_a_usable_answer_the_template_is_used_at_once(explain, bad):
    explanation, llm = explain(bad, GOOD)

    assert explanation["source"] == "template"
    assert explanation["refusals"] == ["round 1: no usable answer from the language model"]
    assert len(llm.prompts) == 1


def test_only_completed_runs_can_be_explained(ontology_service, runs):
    service = ExplanationService(ontology_service, FakeLLM(), runs, 3)

    with pytest.raises(RunNotFoundError):
        service.explain("nothing", "ann")
    with pytest.raises(RunNotCompletedError):
        service.explain("r2", "ann")


def test_the_html_report_shows_the_summary_and_its_source(explain, runs):
    assert "<h2>Summary</h2>" not in render_html(runs.get("r1"), "cdn")

    explain(GOOD)
    by_model = render_html(runs.get("r1"), "cdn")
    explain()
    by_template = render_html(runs.get("r1"), "cdn")

    assert "The data scores 92.7%." in by_model
    assert "every sentence was checked" in by_model
    assert "Written from a template" in by_template


def test_the_sentences_are_escaped_in_the_html_report(runs):
    run = runs.get("r1")
    run.explanation = {"source": "model", "sentences": [{"text": "<script>alert(1)</script>"}]}

    assert "<script>alert(1)" not in render_html(run, "cdn")
