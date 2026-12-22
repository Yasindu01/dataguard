import json

import pandas as pd
import pytest

from dataguard.domain.mapping import DatasetMapping, EntityMapping, FileMapping, PropertyMapping
from dataguard.domain.ontology_change import (
    APPROVED,
    COLUMN_TRIGGER,
    PUBLISHED,
    REJECTED,
    VERIFIED,
    IllegalChangeTransitionError,
)
from dataguard.services.namespaces import DG, SHAPES
from dataguard.services.reasoner import java_is_available
from dataguard.services.refinement.service import ChangeNotFoundError, ColumnNotUnmappedError
from tests.unit.refinement import proposals

pytestmark = pytest.mark.skipif(not java_is_available(), reason="HermiT needs Java")

QUESTION = proposals.GIFT_CARD_QUESTION


def failed_checks(round_):
    return [check.name for check in round_.checks if not check.passed]


def test_a_valid_proposal_is_verified_in_round_1(make_system):
    system = make_system([proposals.answer()])

    change = system.refinement.propose(QUESTION, "for finance", "cora")

    assert change.status == VERIFIED
    assert len(change.rounds) == 1
    assert change.proposal == proposals.VALID
    assert system.refinement.get(change.id) == change


def test_malformed_turtle_is_repaired_in_round_2(make_system):
    malformed = proposals.answer(turtle=proposals.MALFORMED.turtle)
    system = make_system([malformed, proposals.answer()])

    change = system.refinement.propose(QUESTION, "", "cora")

    assert change.status == VERIFIED
    assert [r.number for r in change.rounds] == [1, 2]
    assert failed_checks(change.rounds[0]) == ["syntax"]
    repair_prompt = json.loads(system.llm.prompts[1])
    assert repair_prompt["previous_round"]["answer"]["turtle"] == proposals.MALFORMED.turtle
    assert repair_prompt["previous_round"]["failed_checks"][0].startswith(
        "round 1, syntax: the Turtle does not parse"
    )


def test_an_inconsistent_proposal_is_repaired(make_system):
    inconsistent = proposals.answer(turtle=proposals.INCONSISTENT.turtle)
    system = make_system([inconsistent, proposals.answer()])

    change = system.refinement.propose(QUESTION, "", "cora")

    assert change.status == VERIFIED
    assert failed_checks(change.rounds[0]) == ["consistency"]


def test_a_proposal_that_redefines_a_schema_term_is_refused(make_system):
    redefines = proposals.answer(turtle=proposals.REDEFINES_SCHEMA.turtle)
    system = make_system([redefines] * 3)

    change = system.refinement.propose(QUESTION, "", "cora")

    assert change.status == REJECTED
    assert (
        "round 1, namespace and conventions: schema:paymentMethod already exists"
        in (change.reasons[0])
    )


def test_a_near_duplicate_is_flagged_with_the_existing_iri(make_system):
    duplicate = proposals.answer(
        turtle=proposals.NEAR_DUPLICATE.turtle,
        sparql=proposals.NEAR_DUPLICATE.sparql,
        positive=proposals.NEAR_DUPLICATE.positive_example,
        negative=proposals.NEAR_DUPLICATE.negative_example,
    )
    system = make_system([duplicate], max_rounds=1)

    change = system.refinement.propose("When was each parcel delivered?", "", "cora")

    assert change.status == REJECTED
    assert any(
        "https://github.com/Yasindu01/dataguard/ontology#deliveredDate" in reason
        and "reuse the existing term instead" in reason
        for reason in change.reasons
    )


def test_a_proposal_that_never_passes_is_rejected_after_three_rounds(make_system):
    answers = [
        proposals.answer(turtle=proposals.MALFORMED.turtle),
        proposals.answer(turtle=proposals.INCONSISTENT.turtle),
        proposals.answer(turtle=proposals.REDEFINES_SCHEMA.turtle),
        proposals.answer(),  # never asked for
    ]
    system = make_system(answers)

    change = system.refinement.propose(QUESTION, "", "cora")

    assert change.status == REJECTED
    assert len(change.rounds) == 3
    assert len(system.llm.prompts) == 3
    assert [failed_checks(r) for r in change.rounds] == [
        ["syntax"],
        ["consistency"],
        ["namespace and conventions"],
    ]
    assert [reason.split(",")[0] for reason in change.reasons[:3]] == [
        "round 1",
        "round 2",
        "round 3",
    ]
    assert change.reasons[-1] == "still failing after 3 round(s)"
    assert system.refinement.get(change.id).reasons == change.reasons


def test_no_answer_from_the_model_is_a_failed_round(make_system):
    system = make_system([])

    change = system.refinement.propose(QUESTION, "", "cora")

    assert change.status == REJECTED
    assert change.rounds[0].error.startswith("no usable answer from the language model")
    assert len(change.rounds) == 3


def test_a_verified_proposal_is_not_published_until_approved(make_system):
    system = make_system([proposals.answer()])
    change = system.refinement.propose(QUESTION, "", "cora")

    with pytest.raises(IllegalChangeTransitionError):
        system.refinement.publish(change.id, "cora")

    assert system.refinement.get(change.id).status == VERIFIED
    assert len(system.versions.list_versions()) == 1
    assert (DG.GiftCardPayment, None, None) not in system.ontology.graph


def test_publishing_creates_a_version_and_recompiles_the_shapes(make_system):
    answer = proposals.answer(
        turtle=proposals.WITH_CONSTRAINT.turtle,
        sparql=proposals.WITH_CONSTRAINT.sparql,
        positive=proposals.WITH_CONSTRAINT.positive_example,
        negative=proposals.WITH_CONSTRAINT.negative_example,
    )
    system = make_system([answer])
    base = system.ontology.version
    change = system.refinement.propose("Which orders used a coupon?", "", "cora")
    assert (SHAPES["C13-Pattern"], None, None) not in system.validation.shapes

    approved = system.refinement.approve(change.id, "cora")
    published = system.refinement.publish(change.id, "cora")

    assert approved.status == APPROVED
    assert published.status == PUBLISHED
    assert published.approved_by == "cora" and published.approved_at is not None
    assert published.published_version == 2
    version = system.versions.get(2)
    assert version.is_active and version.author == "cora" and version.parent == 1
    assert version.version_info == system.ontology.version != base
    assert (DG.C13, None, None) in system.ontology.graph
    assert (SHAPES["C13-Pattern"], None, None) in system.validation.shapes


def test_publishing_is_refused_when_the_active_ontology_changed(make_system):
    person = proposals.answer(
        turtle=proposals.GIFT_CARD_TURTLE.replace("schema:PaymentMethod", "schema:Person"),
        sparql="SELECT ?x WHERE { ?x a <https://schema.org/Person> }",
        positive="ex:p a schema:Person .",
        negative="ex:q a schema:Order .",
    )
    system = make_system([proposals.answer(), person])
    first = system.refinement.propose(QUESTION, "", "cora")
    second = system.refinement.propose("Which people pay by gift card?", "", "cora")
    assert second.status == VERIFIED  # alone it is fine
    for change in (first, second):
        system.refinement.approve(change.id, "cora")
    system.refinement.publish(first.id, "cora")

    refused = system.refinement.publish(second.id, "cora")

    assert refused.status == REJECTED
    assert refused.reasons == [
        "refused at publishing: dg:GiftCardPayment can never have an individual"
    ]
    assert len(system.versions.list_versions()) == 2


def test_the_curator_can_reject_a_verified_change(make_system):
    system = make_system([proposals.answer()])
    change = system.refinement.propose(QUESTION, "", "cora")

    rejected = system.refinement.reject(change.id, "cora", "not needed")

    assert rejected.status == REJECTED
    assert rejected.reasons == ["rejected by cora: not needed"]
    assert system.refinement.list_changes() == [rejected]


def test_an_unknown_change(make_system):
    with pytest.raises(ChangeNotFoundError):
        make_system().refinement.get("nope")


TABLES = {
    "orders.csv": pd.DataFrame({"order_id": ["1", "2", "3"], "coupon": ["SPRING25", "", "VIP10"]})
}
MAPPING = DatasetMapping(
    (
        FileMapping(
            "orders.csv",
            (
                EntityMapping(
                    "order",
                    "schema:Order",
                    properties=(PropertyMapping("order_id", "schema:orderNumber"),),
                ),
            ),
        ),
    )
)


def test_an_unmapped_column_starts_a_proposal_end_to_end(make_system):
    coupon = proposals.answer(
        turtle=proposals.COUPON.turtle,
        sparql=proposals.COUPON.sparql,
        positive=proposals.COUPON.positive_example,
        negative=proposals.COUPON.negative_example,
    )
    system = make_system([coupon])

    change = system.refinement.propose_for_column(
        TABLES, MAPPING, "orders.csv", "coupon", "", "cora"
    )
    system.refinement.approve(change.id, "cora")
    system.refinement.publish(change.id, "cora")

    assert change.trigger == COLUMN_TRIGGER
    assert change.status == VERIFIED
    assert "unmapped column 'coupon'" in change.question
    assert "which orders have a coupon?" in change.question
    prompt = json.loads(system.llm.prompts[0])
    assert prompt["columns"] == [{"name": "coupon", "masked_samples": ["aaaaaa99", "aaa99"]}]
    assert "SPRING25" not in system.llm.prompts[0]
    assert (DG.couponCode, None, None) in system.ontology.graph


@pytest.mark.parametrize(
    ("file", "column", "message"),
    [
        ("orders.csv", "order_id", "already mapped"),
        ("orders.csv", "missing", "There is no column"),
        ("other.csv", "coupon", "There is no column"),
    ],
)
def test_the_column_trigger_needs_an_unmapped_column(make_system, file, column, message):
    with pytest.raises(ColumnNotUnmappedError, match=message):
        make_system().refinement.propose_for_column(TABLES, MAPPING, file, column, "", "cora")
