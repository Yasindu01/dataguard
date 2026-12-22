"""Formula-based quality metrics (simple arithmetic, no reasoning).

- pass rate of a constraint: 1 - failing individuals / checked individuals
- score of a dimension: the weighted mean of the pass rates of its constraints
- overall score: the mean of the dimension scores

A value is ``None`` when nothing could be measured, so that "no data" is never shown as 0%
or 100%.
"""

from collections.abc import Mapping


def pass_rate(failing: int, checked: int) -> float | None:
    """The share of checked individuals that respect the constraint."""
    if checked <= 0:
        return None
    if not 0 <= failing <= checked:
        raise ValueError(f"failing ({failing}) must be between 0 and checked ({checked})")
    return 1 - failing / checked


def weighted_mean(values: Mapping[str, float | None], weights: Mapping[str, float]) -> float | None:
    """The mean of the values that are not ``None``. A name without a weight has weight 1."""
    total = 0.0
    weight_sum = 0.0
    for name, value in values.items():
        if value is None:
            continue
        weight = weights.get(name, 1.0)
        if weight < 0:
            raise ValueError(f"the weight of {name} is negative")
        total += weight * value
        weight_sum += weight
    return total / weight_sum if weight_sum > 0 else None


def overall_score(dimension_scores: Mapping[str, float | None]) -> float | None:
    """The mean of the dimension scores that could be measured; every dimension counts once."""
    return weighted_mean(dimension_scores, {})
