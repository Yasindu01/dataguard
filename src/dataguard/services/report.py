"""Turns a completed run into a readable report or an export file.

- HTML: Jinja2 fills ``templates/report.html``; Plotly draws the charts. Every value from the
  data is escaped by Jinja2, so a cell that contains HTML is shown as text. Plotly's script is
  either embedded (``offline``: about 4.8 MB, works without internet) or loaded from the
  Plotly CDN (``cdn``: a small file that needs internet to show the charts).
- CSV: one line per violation.
- JSON: the stored summary.
- Turtle: the DQV measurements.
"""

import csv
import io
import json
from importlib import resources
from typing import Any

import plotly.graph_objects as go
from jinja2 import Environment, select_autoescape

from dataguard.domain.run import COMPLETED, Run

FORMATS = {
    "json": "application/json",
    "csv": "text/csv",
    "ttl": "text/turtle",
}
CSV_COLUMNS = (
    "source_file",
    "source_row",
    "constraint_id",
    "severity",
    "dimension",
    "value",
    "message",
)
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
PLOTLY_MODES: dict[str, bool | str] = {"offline": True, "cdn": "cdn"}


class RunNotCompletedError(ValueError):
    """Reports exist only for completed runs."""


class UnknownFormatError(ValueError):
    """The export format is not json, csv or ttl."""


def _environment() -> Environment:
    return Environment(autoescape=select_autoescape(default=True, default_for_string=True))


def render_html(run: Run, plotly_mode: str = "offline") -> str:
    """The report as one HTML page, with Plotly embedded (``offline``) or from the CDN."""
    if plotly_mode not in PLOTLY_MODES:
        raise ValueError(f"Unknown Plotly mode '{plotly_mode}': use offline or cdn")
    summary = completed_summary(run)
    template_text = resources.files("dataguard.services").joinpath("templates/report.html")
    template = _environment().from_string(template_text.read_text(encoding="utf-8"))
    return template.render(
        run=run,
        summary=summary,
        percent=_percent,
        dimension_chart=_dimension_chart(summary, PLOTLY_MODES[plotly_mode]),
        constraint_chart=_constraint_chart(summary),
    )


def export(run: Run, file_format: str) -> tuple[str, str]:
    """Return the content and the media type of an export."""
    if file_format not in FORMATS:
        raise UnknownFormatError(f"Unknown format '{file_format}': use json, csv or ttl")
    summary = completed_summary(run)
    if file_format == "json":
        content = json.dumps(summary, indent=2, ensure_ascii=False)
    elif file_format == "csv":
        content = _violations_csv(summary["violations"])
    else:
        content = run.dqv_turtle or ""
    return content, FORMATS[file_format]


def completed_summary(run: Run) -> dict[str, Any]:
    """The stored results of a run, or an error when it is not completed."""
    if run.status != COMPLETED or run.summary is None:
        raise RunNotCompletedError(f"Run '{run.id}' is {run.status}: there is no report")
    return run.summary


def _violations_csv(violations: list[dict[str, Any]]) -> str:
    """One line per violation.

    A cell that starts like a spreadsheet formula gets a leading apostrophe, so that opening
    the file cannot run a formula written in the data. A negative number is left as it is.
    """
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for violation in violations:
        writer.writerow(_safe_cell(violation[name]) for name in CSV_COLUMNS)
    return output.getvalue()


def _safe_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_START) and not _is_number(text):
        return "'" + text
    return text


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _dimension_chart(summary: dict[str, Any], plotly_script: bool | str) -> str:
    """The first chart also brings Plotly's script, so the second one does not need it."""
    dimensions = [d for d in summary["dimensions"] if d["score"] is not None]
    figure = go.Figure(
        go.Bar(
            x=[d["dimension"] for d in dimensions],
            y=[d["score"] * 100 for d in dimensions],
            text=[_percent(d["score"]) for d in dimensions],
        )
    )
    figure.update_layout(title="Score per dimension (%)", yaxis_range=[0, 100], height=360)
    return str(figure.to_html(full_html=False, include_plotlyjs=plotly_script))


def _constraint_chart(summary: dict[str, Any]) -> str:
    constraints = summary["constraints"]
    figure = go.Figure(
        go.Bar(
            x=[c["constraint_id"] for c in constraints],
            y=[c["results"] for c in constraints],
        )
    )
    figure.update_layout(title="Violations per constraint", height=360)
    return str(figure.to_html(full_html=False, include_plotlyjs=False))
