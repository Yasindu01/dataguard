import json
from datetime import UTC, datetime

import pytest

from dataguard.domain.run import Run
from dataguard.services.report import (
    RunNotCompletedError,
    UnknownFormatError,
    export,
    render_html,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def violation(value: str) -> dict:
    return {
        "constraint_id": "C9",
        "severity": "Warning",
        "dimension": "Accuracy",
        "focus_node": "http://x",
        "source_file": "items.csv",
        "source_row": 3,
        "value": value,
        "message": "Not an ISO 4217 code",
    }


def completed_run(values=("<script>alert(1)</script>",)) -> Run:
    summary = {
        "dataset_id": "d1",
        "mapping_version": 1,
        "ontology_version": "0.4.0",
        "overall_score": 0.75,
        "dimensions": [
            {"dimension": "Accuracy", "score": 0.75, "constraints": ["C9"], "violations": 1},
            {"dimension": "Currentness", "score": None, "constraints": ["C10"], "violations": 0},
        ],
        "constraints": [
            {
                "constraint_id": "C9",
                "label": "C9: currency code",
                "dimension": "Accuracy",
                "severity": "Warning",
                "checked": 4,
                "failing": 1,
                "results": 1,
                "pass_rate": 0.75,
                "missing": [],
            }
        ],
        "coverage": {"classes": [], "properties": [], "description": "order item data"},
        "verdicts": [
            {
                "profile": "RevenueReporting",
                "label": "revenue reporting",
                "verdict": "WARN",
                "blocking": [
                    {
                        "constraint_id": "C9",
                        "label": "C9: currency code",
                        "severity": "Warning",
                        "count": 1,
                    }
                ],
                "missing": [],
            }
        ],
        "violations": [violation(v) for v in values],
        "unresolved_links": [{"file": "items.csv", "row": 7, "column": "ord_id", "value": "999"}],
    }
    return Run("r1", "d1", 1, NOW, "completed", NOW, None, summary, "@prefix dqv: <x> .")


def test_html_report_shows_scores_verdicts_and_violations():
    html = render_html(completed_run(("$",)))

    assert "75.0%" in html
    assert "revenue reporting" in html and "WARN" in html
    assert "items.csv" in html and "Not an ISO 4217 code" in html
    assert "plotly" in html.lower()
    assert "Links that point to nothing (1)" in html


def test_values_from_the_data_are_escaped_in_html():
    html = render_html(completed_run())

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_json_export_is_the_summary():
    content, media_type = export(completed_run(), "json")

    assert media_type == "application/json"
    assert json.loads(content)["overall_score"] == 0.75


def test_csv_export_has_one_line_per_violation_and_blocks_formulas():
    content, media_type = export(completed_run(("=1+1", "-3", "-cmd", "EUR")), "csv")

    lines = content.splitlines()
    assert media_type == "text/csv"
    assert lines[0] == "source_file,source_row,constraint_id,severity,dimension,value,message"
    assert [line.split(",")[5] for line in lines[1:]] == ["'=1+1", "-3", "'-cmd", "EUR"]


def test_turtle_export_is_the_dqv_graph():
    assert export(completed_run(), "ttl") == ("@prefix dqv: <x> .", "text/turtle")


def test_unknown_format_is_refused():
    with pytest.raises(UnknownFormatError):
        export(completed_run(), "xml")


def test_a_run_that_is_not_completed_has_no_report():
    run = Run("r2", "d1", 1, NOW, status="failed", error="lift: bad mapping")

    with pytest.raises(RunNotCompletedError, match="failed"):
        render_html(run)


def test_the_offline_report_embeds_plotly():
    html = render_html(completed_run())

    assert len(html) > 1_000_000
    assert 'src="https://cdn.plot.ly' not in html


def test_the_cdn_report_is_small_and_loads_plotly_from_the_cdn():
    html = render_html(completed_run(), "cdn")

    assert len(html) < 100_000
    assert 'src="https://cdn.plot.ly/plotly-' in html
    assert html.count("cdn.plot.ly/plotly-") == 1


def test_an_unknown_plotly_mode():
    with pytest.raises(ValueError, match="offline or cdn"):
        render_html(completed_run(), "inline")
