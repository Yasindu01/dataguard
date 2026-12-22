from datetime import UTC, datetime
from itertools import product

import pytest

from dataguard.domain.run import (
    COMPLETED,
    CREATED,
    FAILED,
    MAPPING,
    STATES,
    VALIDATING,
    IllegalTransitionError,
    Run,
    RunInfo,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
LEGAL = {
    (CREATED, MAPPING),
    (CREATED, FAILED),
    (MAPPING, VALIDATING),
    (MAPPING, FAILED),
    (VALIDATING, COMPLETED),
    (VALIDATING, FAILED),
}
ILLEGAL = sorted(set(product(STATES, STATES)) - LEGAL)


def run_in(status: str) -> Run:
    return Run("r1", "d1", 1, NOW, status=status)


@pytest.mark.parametrize(("start", "target"), sorted(LEGAL))
def test_legal_transitions(start, target):
    run = run_in(start)

    run.move_to(target)

    assert run.status == target


@pytest.mark.parametrize(("start", "target"), ILLEGAL)
def test_illegal_transitions_are_refused(start, target):
    run = run_in(start)

    with pytest.raises(IllegalTransitionError):
        run.move_to(target)
    assert run.status == start


def test_every_other_pair_of_states_is_illegal():
    assert len(ILLEGAL) == 25 - len(LEGAL) == 19


def test_complete_and_fail_store_their_results():
    done = run_in(VALIDATING)
    done.complete({"overall_score": 0.9}, "ttl", NOW)
    assert (done.status, done.summary, done.dqv_turtle, done.finished_at) == (
        COMPLETED,
        {"overall_score": 0.9},
        "ttl",
        NOW,
    )
    assert RunInfo.of(done).overall_score == 0.9

    broken = run_in(MAPPING)
    broken.fail("lift: bad mapping", NOW)
    assert (broken.status, broken.error) == (FAILED, "lift: bad mapping")


def test_final_states_have_no_next_state():
    assert STATES[COMPLETED].is_final and STATES[FAILED].is_final
    assert not STATES[CREATED].is_final


def test_a_completed_run_cannot_fail_afterwards():
    run = run_in(COMPLETED)

    with pytest.raises(IllegalTransitionError):
        run.fail("late error", NOW)
