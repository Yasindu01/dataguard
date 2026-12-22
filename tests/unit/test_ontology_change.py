from datetime import UTC, datetime
from itertools import product

import pytest

from dataguard.domain.ontology_change import (
    APPROVED,
    CHANGE_STATES,
    PROPOSED,
    PUBLISHED,
    QUESTION_TRIGGER,
    REJECTED,
    VERIFIED,
    VERIFYING,
    CheckResult,
    IllegalChangeTransitionError,
    OntologyChange,
    Proposal,
    Round,
    rounds_from_json,
    rounds_to_json,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
LEGAL = {
    (PROPOSED, VERIFYING),
    (VERIFYING, VERIFIED),
    (VERIFYING, REJECTED),
    (VERIFIED, APPROVED),
    (VERIFIED, REJECTED),
    (APPROVED, PUBLISHED),
    (APPROVED, REJECTED),
}
ILLEGAL = sorted(set(product(CHANGE_STATES, CHANGE_STATES)) - LEGAL)
PROPOSAL = Proposal("dg:x a owl:Class .", "SELECT ?x WHERE {}", "", "", "because")


def change_in(status: str) -> OntologyChange:
    return OntologyChange("c1", "Which orders?", "", QUESTION_TRIGGER, "cora", NOW, status=status)


@pytest.mark.parametrize(("start", "target"), sorted(LEGAL))
def test_legal_transitions(start, target):
    change = change_in(start)

    change.move_to(target)

    assert change.status == target


@pytest.mark.parametrize(("start", "target"), ILLEGAL)
def test_illegal_transitions_are_refused(start, target):
    change = change_in(start)

    with pytest.raises(IllegalChangeTransitionError, match=f"from '{start}' to '{target}'"):
        change.move_to(target)

    assert change.status == start


def test_a_change_cannot_be_published_without_approval():
    change = change_in(VERIFIED)

    with pytest.raises(IllegalChangeTransitionError):
        change.move_to(PUBLISHED)


def test_approval_records_who_and_when():
    change = change_in(VERIFIED)

    change.approve("cora", NOW)

    assert (change.status, change.approved_by, change.approved_at) == (APPROVED, "cora", NOW)


def test_reject_keeps_every_reason():
    change = change_in(VERIFYING)

    change.reject(["a", "b"])

    assert change.status == REJECTED
    assert change.reasons == ["a", "b"]


def test_a_round_lists_its_failures():
    round_ = Round(
        2,
        PROPOSAL,
        (CheckResult("syntax", True), CheckResult("reuse", False, ("use schema:name",))),
    )

    assert not round_.passed
    assert round_.failures() == ["round 2, reuse: use schema:name"]


def test_a_round_without_an_answer_did_not_pass():
    round_ = Round(1, None, error="the model gave no answer")

    assert not round_.passed
    assert round_.failures() == ["round 1: the model gave no answer"]


def test_rounds_survive_json():
    rounds = [
        Round(1, None, error="timeout"),
        Round(2, PROPOSAL, (CheckResult("syntax", True, ("ok",)),)),
    ]

    assert rounds_from_json(rounds_to_json(rounds)) == rounds


def test_the_proposal_is_the_one_of_the_last_round():
    change = change_in(VERIFIED)
    assert change.proposal is None

    change.rounds = [Round(1, None, error="x"), Round(2, PROPOSAL)]

    assert change.proposal == PROPOSAL
