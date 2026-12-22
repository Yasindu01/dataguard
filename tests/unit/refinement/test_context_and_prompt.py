import json

import pytest

from dataguard.adapters.embeddings.tfidf import TfidfEmbeddings
from dataguard.adapters.llm.prompt_builder import ColumnSample
from dataguard.domain.ontology_change import CheckResult, Proposal, Round
from dataguard.services.namespaces import DG
from dataguard.services.refinement.context import (
    build_context,
    constraint_vocabulary,
    next_constraint_name,
)
from dataguard.services.refinement.prompt import (
    ANSWER_SCHEMA,
    Request,
    build_prompt,
    read_answer,
    turtle_prefixes,
)

QUESTION = "Which orders were paid by a gift card?"


@pytest.fixture(scope="module")
def context(ontology_service):
    return build_context(ontology_service.graph, QUESTION, TfidfEmbeddings(), 15)


def test_the_context_holds_the_nearby_terms_and_not_the_whole_ontology(context, ontology_service):
    keys = [term.key for term in context]

    assert keys[0] == "schema:Order"
    assert "schema:paymentMethod" in keys
    assert "schema:PaymentMethod" in keys  # the range of a nearby property
    assert len(keys) == len(set(keys))
    assert len(keys) < len(set(ontology_service.graph.subjects()))


def test_the_context_always_holds_the_constraint_vocabulary(context, ontology_service):
    keys = {term.key for term in context}

    assert {"dg:QualityConstraint", "dg:onClass", "dg:severity", "dg:Violation"} <= keys
    assert DG.measuresDimension in constraint_vocabulary(ontology_service.graph)


def test_the_next_constraint_name(ontology_service):
    assert next_constraint_name(ontology_service.graph) == "dg:C13"


def test_the_first_prompt_holds_the_request_rules_and_terms(context):
    prompt = json.loads(build_prompt(Request(QUESTION, "for the finance team"), context, "dg:C13"))

    assert prompt["request"] == {"competency_question": QUESTION, "note": "for the finance team"}
    assert any("dg:C13" in rule for rule in prompt["naming_rules"])
    assert prompt["columns"] == []
    assert "previous_round" not in prompt
    assert set(prompt) == {"task", "request", "naming_rules", "columns", "ontology_terms"}


def test_a_column_request_sends_only_masked_values(context):
    column = ColumnSample("coupon_code", ["SPRING-2025", "VIP10", "SPRING-2025"])

    prompt = build_prompt(Request("q", column=column), context, "dg:C13")

    assert json.loads(prompt)["columns"] == [
        {"name": "coupon_code", "masked_samples": ["aaaaaa-9999", "aaa99"]}
    ]
    assert "SPRING" not in prompt and "VIP10" not in prompt


def test_a_repair_prompt_holds_the_previous_answer_and_its_failures(context):
    proposal = Proposal("dg:X a owl:Class .", "SELECT ?x {}", "", "", "r")
    previous = Round(1, proposal, (CheckResult("syntax", False, ("bad Turtle",)),))

    prompt = json.loads(build_prompt(Request(QUESTION), context, "dg:C13", previous))

    assert prompt["previous_round"]["answer"]["turtle"] == "dg:X a owl:Class ."
    assert prompt["previous_round"]["failed_checks"] == ["round 1, syntax: bad Turtle"]


def test_a_repair_prompt_after_no_answer(context):
    prompt = json.loads(
        build_prompt(Request(QUESTION), context, "dg:C13", Round(1, None, error="timeout"))
    )

    assert prompt["previous_round"] == {"answer": None, "failed_checks": ["round 1: timeout"]}


def test_the_answer_schema_and_reading():
    answer = {key: "x" for key in ANSWER_SCHEMA["required"]}

    assert read_answer(answer) == Proposal("x", "x", "x", "x", "x")
    assert ANSWER_SCHEMA["additionalProperties"] is False
    assert turtle_prefixes().startswith(
        "@prefix dg: <https://github.com/Yasindu01/dataguard/ontology#> ."
    )
