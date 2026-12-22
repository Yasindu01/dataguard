"""Page: run assessments and read their results."""

from typing import Any

import streamlit as st

from dataguard.ui.api_client import Api
from dataguard.ui.common import (
    WORK_WITH_DATA,
    Me,
    choose_dataset,
    finish,
    may,
    percent,
    plain,
    short_time,
)

# What can be downloaded: the end of the address, its parameters, the file name, the type.
FILES: dict[str, tuple[str, dict[str, str], str, str]] = {
    "HTML report": ("report.html", {}, "report.html", "text/html"),
    "Violations (CSV)": ("export", {"format": "csv"}, "violations.csv", "text/csv"),
    "Summary (JSON)": ("export", {"format": "json"}, "summary.json", "application/json"),
    "Measurements (DQV, Turtle)": ("export", {"format": "ttl"}, "measurements.ttl", "text/turtle"),
}


def show(api: Api, me: Me) -> None:
    """Start a run (Analyst) and show the results of a chosen run."""
    st.header("Assessments")
    if may(me, WORK_WITH_DATA):
        _start(api)
    runs = {run["id"]: run for run in api.get("/runs")}
    if not runs:
        st.info("There is no assessment yet.")
        return
    names = {d["id"]: d["name"] for d in api.get("/datasets")}

    def label(run_id: str) -> str:
        run = runs[run_id]
        return (
            f"{short_time(run['created_at'])} - {names.get(run['dataset_id'], '?')} - "
            f"{run['status']}, score {percent(run['overall_score'])}"
        )

    run_id = st.selectbox("Assessment", list(runs), format_func=label, key="run")
    run = api.get(f"/runs/{run_id}")
    if run["status"] != "completed":
        st.error(plain(f"This run is {run['status']}: {run['error']}"))
    else:
        _show_result(api, me, run)
    if may(me, WORK_WITH_DATA) and run["created_by"] == me["username"]:
        _delete(api, run_id)


def _start(api: Api) -> None:
    st.subheader("Assess a dataset")
    dataset = choose_dataset(api, "assess_dataset")
    if dataset and st.button("Start the assessment", type="primary", key="assess"):
        with st.spinner("Checking the data against the ontology ..."):
            run = api.post(f"/datasets/{dataset['id']}/assess")
        # Forgetting the old choice is not enough: the browser keeps it until it gets a new one.
        st.session_state["run"] = run["id"]
        finish(f"The assessment is ready. Overall score: {percent(run['overall_score'])}.")


def _show_result(api: Api, me: Me, run: dict[str, Any]) -> None:
    summary = run["summary"]
    score, version, author = st.columns(3)
    score.metric("Overall score", percent(summary["overall_score"]))
    version.metric("Ontology version", summary["ontology_version"])
    author.metric("Started by", run["created_by"] or "unknown")
    _show_verdicts(summary["verdicts"])
    _show_explanation(api, me, run)

    left, right = st.columns(2)
    left.subheader("Score per dimension (%)")
    scored = [d for d in summary["dimensions"] if d["score"] is not None]
    left.bar_chart(
        {
            "Dimension": [d["dimension"] for d in scored],
            "Score": [d["score"] * 100 for d in scored],
        },
        x="Dimension",
        y="Score",
    )
    right.subheader("Problems per rule")
    right.bar_chart(
        {
            "Rule": [c["label"] for c in summary["constraints"]],
            "Problems": [c["results"] for c in summary["constraints"]],
        },
        x="Rule",
        y="Problems",
        horizontal=True,
        sort=False,  # keep the order C1, C2 ... C10
    )
    st.write(f"The data: {plain(summary['coverage']['description'])}.")

    st.subheader(f"Problems found ({len(summary['violations'])})")
    st.dataframe(
        [
            {
                "File": v["source_file"],
                "Row": v["source_row"],
                "Rule": v["constraint_id"],
                "Severity": v["severity"],
                "Dimension": v["dimension"],
                "Value": v["value"],
                "Message": v["message"],
            }
            for v in summary["violations"]
        ],
        hide_index=True,
    )
    if summary["unresolved_links"]:
        st.subheader(f"Links that point to nothing ({len(summary['unresolved_links'])})")
        st.dataframe(summary["unresolved_links"], hide_index=True)
    _show_downloads(api, run["id"])


def _show_verdicts(verdicts: list[dict[str, Any]]) -> None:
    """One coloured box per purpose, with the rules that block it."""
    boxes = {"PASS": st.success, "WARN": st.warning, "FAIL": st.error}
    st.subheader("Is the data fit for ...")
    for verdict in verdicts:
        text = f"**{plain(verdict['label'])}: {verdict['verdict']}**"
        blocking = [f"{b['label']} ({b['count']})" for b in verdict["blocking"]]
        if blocking:
            text += f" because of {plain(', '.join(blocking))}"
        if verdict["missing"]:
            text += f" because the data does not have {plain(', '.join(verdict['missing']))}"
        boxes.get(verdict["verdict"], st.info)(text)


def _show_explanation(api: Api, me: Me, run: dict[str, Any]) -> None:
    """The stored summary in plain language, and a button to write (a new) one."""
    st.subheader("Summary")
    explanation = run["explanation"]
    if explanation is None:
        st.write("There is no summary yet.")
    else:
        st.write(" ".join(plain(s["text"]) for s in explanation["sentences"]))
        if explanation["source"] == "model":
            st.caption("Written by a language model; every sentence was checked with the report.")
        else:
            st.caption("Written from a template with the results of the report.")
        if explanation["refusals"]:
            with st.expander("Why earlier answers of the model were not used"):
                for refusal in explanation["refusals"]:
                    st.write(plain(refusal))
    if may(me, WORK_WITH_DATA):
        label = "Write a summary" if explanation is None else "Write a new summary"
        if st.button(label, key="explain"):
            with st.spinner("Writing and checking the summary ..."):
                api.post(f"/runs/{run['id']}/explanation")
            finish("The summary is ready.")


def _show_downloads(api: Api, run_id: str) -> None:
    """Load a file only when asked: the HTML report can have several megabytes."""
    st.subheader("Download")
    kind = st.selectbox("File", list(FILES), key="download_kind")
    path, params, file_name, media_type = FILES[kind]
    if st.button("Prepare the file", key="prepare"):
        content = api.download(f"/runs/{run_id}/{path}", **params)
        st.download_button(f"Save {file_name}", content, file_name, media_type, key="save")


def _delete(api: Api, run_id: str) -> None:
    with st.expander("Delete this assessment"):
        sure = st.checkbox("Yes, delete it", key="sure_run")
        if st.button("Delete", disabled=not sure, key="delete_run"):
            api.delete(f"/runs/{run_id}")
            st.session_state.pop("run", None)
            st.session_state.pop("sure_run", None)  # ask again for the next one
            finish("The assessment is deleted.")
