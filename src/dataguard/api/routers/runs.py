"""Endpoints for assessments and their runs."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response

from dataguard.api.dependencies import (
    get_assessment_service,
    get_dataset_service,
    get_explanation_service,
)
from dataguard.api.security import Analyst, Reader
from dataguard.domain.run import Run, RunInfo
from dataguard.services.assessment import AssessmentService
from dataguard.services.dataset_service import DatasetService
from dataguard.services.explanations.service import ExplanationService
from dataguard.services.report import export, render_html

router = APIRouter(tags=["runs"])

Datasets = Annotated[DatasetService, Depends(get_dataset_service)]
Assessments = Annotated[AssessmentService, Depends(get_assessment_service)]
Explanations = Annotated[ExplanationService, Depends(get_explanation_service)]


@router.post("/datasets/{dataset_id}/assess", status_code=201)
def assess_dataset(
    dataset_id: str, datasets: Datasets, assessments: Assessments, user: Analyst
) -> RunInfo:
    """Assess a dataset with its newest confirmed mapping, and save the run."""
    mapping = datasets.get_confirmed_mapping(dataset_id)
    tables = datasets.load_tables(dataset_id)
    run = assessments.assess(dataset_id, tables, mapping, user.username)
    return RunInfo.of(run)


@router.get("/runs")
def list_runs(assessments: Assessments, user: Reader) -> list[RunInfo]:
    """List all runs, the newest first."""
    return [RunInfo.of(run) for run in assessments.list_runs()]


@router.get("/runs/{run_id}")
def read_run(run_id: str, assessments: Assessments, user: Reader) -> Run:
    """Show one run with its summary and its DQV measurements."""
    return assessments.get_run(run_id)


@router.post("/runs/{run_id}/explanation", status_code=201)
def explain_run(run_id: str, explanations: Explanations, user: Analyst) -> Run:
    """Write a plain-language summary of a completed run and store it with the run.

    Every sentence is checked against the report; the template is used when none passes.
    """
    return explanations.explain(run_id, user.username)


@router.get("/runs/{run_id}/report.html", response_class=HTMLResponse)
def read_report(
    run_id: str, assessments: Assessments, user: Reader, request: Request
) -> HTMLResponse:
    """Show the report of a completed run."""
    plotly_mode = request.app.state.report_plotly
    return HTMLResponse(render_html(assessments.get_run(run_id), plotly_mode))


@router.get("/runs/{run_id}/export")
def export_run(
    run_id: str,
    assessments: Assessments,
    user: Reader,
    file_format: Annotated[Literal["json", "csv", "ttl"], Query(alias="format")] = "json",
) -> Response:
    """Download the summary (json), the violations (csv) or the DQV measurements (ttl)."""
    content, media_type = export(assessments.get_run(run_id), file_format)
    headers = {"Content-Disposition": f'attachment; filename="run-{run_id}.{file_format}"'}
    return Response(content, media_type=media_type, headers=headers)


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: str, assessments: Assessments, user: Analyst) -> None:
    """Delete a run. An Analyst may delete only the runs they started."""
    assessments.delete_run(run_id, user.username)
