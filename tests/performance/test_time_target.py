"""An assessment of 10,000 orders takes at most 60 seconds.

The test is slow, so it runs only when asked: ``pytest -m slow``. CI has a job for it.
"""

import pytest

from tests.performance.time_assessment import assess_generated_orders

ORDERS = 10_000
MAX_SECONDS = 60


@pytest.mark.slow
def test_10000_orders_are_assessed_within_60_seconds():
    result = assess_generated_orders(ORDERS)

    print(f"{result.rows} rows, {result.seconds:.1f} s, stages: {result.stage_seconds}")
    assert result.run.summary is not None
    assert result.run.summary["violations"], "the generated data contains planted errors"
    assert result.seconds <= MAX_SECONDS
