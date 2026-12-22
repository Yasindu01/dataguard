import pytest

from dataguard.services.metrics import overall_score, pass_rate, weighted_mean


def test_pass_rate_is_the_share_of_individuals_without_a_problem():
    assert pass_rate(failing=2, checked=21) == pytest.approx(19 / 21)
    assert pass_rate(failing=0, checked=5) == 1.0
    assert pass_rate(failing=5, checked=5) == 0.0


def test_pass_rate_of_nothing_checked_is_unknown():
    assert pass_rate(failing=0, checked=0) is None


@pytest.mark.parametrize(("failing", "checked"), [(-1, 5), (6, 5)])
def test_impossible_counts_are_refused(failing, checked):
    with pytest.raises(ValueError):
        pass_rate(failing, checked)


def test_weighted_mean_by_hand():
    # (2 * 0.5 + 1 * 1.0) / 3 = 2 / 3
    assert weighted_mean({"C1": 0.5, "C4": 1.0}, {"C1": 2}) == pytest.approx(2 / 3)


def test_weighted_mean_leaves_out_unknown_values():
    assert weighted_mean({"C1": 0.5, "C4": None}, {}) == 0.5
    assert weighted_mean({"C1": None}, {}) is None


def test_weight_zero_and_negative_weights():
    assert weighted_mean({"C1": 0.5, "C4": 1.0}, {"C4": 0}) == 0.5
    assert weighted_mean({"C1": 0.5}, {"C1": 0}) is None
    with pytest.raises(ValueError, match="negative"):
        weighted_mean({"C1": 0.5}, {"C1": -1})


def test_overall_score_is_the_mean_of_the_measured_dimensions():
    assert overall_score({"Accuracy": 0.8, "Completeness": 0.6, "Currentness": None}) == 0.7
    assert overall_score({}) is None
