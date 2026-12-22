"""Page: ontology changes (proposals, checks, decisions) and ontology versions."""

from typing import Any

import streamlit as st

from dataguard.ui.api_client import Api
from dataguard.ui.common import (
    CHANGE_ONTOLOGY,
    Me,
    choose_dataset,
    finish,
    may,
    plain,
    short_time,
)


def show(api: Api, me: Me) -> None:
    """Show the changes and the versions. A Curator can also propose and decide."""
    st.header("Ontology")
    curator = may(me, CHANGE_ONTOLOGY)
    part = st.radio(
        "Part", ["Changes", "Versions"], horizontal=True, label_visibility="collapsed", key="part"
    )
    if part == "Changes":
        if curator:
            _propose(api)
        _show_changes(api, curator)
    else:
        _show_versions(api, curator)


def _propose(api: Api) -> None:
    with st.expander("Ask for a new concept or rule"):
        start = st.radio(
            "Start from", ["A question", "A column without a meaning"], key="start_from"
        )
        if start == "A question":
            question = st.text_input(
                "Question that the ontology should answer",
                placeholder="Which orders were paid by a gift card?",
                key="question",
            )
            note = st.text_area("Note (optional)", key="question_note")
            path = "/ontology/changes"
            body: dict[str, Any] = {"question": question, "note": note}
        else:
            dataset = choose_dataset(api, "column_dataset")
            if dataset is None:
                return
            file = st.selectbox("File", [f["name"] for f in dataset["files"]], key="column_file")
            column = st.text_input("Column that the mapping left out", key="column_name")
            note = st.text_area("Note (optional)", key="column_note")
            path = "/ontology/changes/from-column"
            body = {"dataset_id": dataset["id"], "file": file, "column": column, "note": note}
        if st.button("Ask for a proposal", key="ask"):
            with st.spinner("The model proposes, the checks decide ..."):
                change = api.post(path, json=body)
            st.session_state.pop("change", None)  # show the new change, which is the first one
            finish(f"The request is {change['status']}.")


def _show_changes(api: Api, curator: bool) -> None:
    changes = {change["id"]: change for change in api.get("/ontology/changes")}
    if not changes:
        st.info("No change was proposed yet.")
        return
    change_id = st.selectbox(
        "Change",
        list(changes),
        format_func=lambda i: f"{changes[i]['question']} ({changes[i]['status']})",
        key="change",
    )
    change = changes[change_id]
    st.write(
        f"Status: **{change['status']}**, asked by {plain(change['created_by'])} "
        f"on {short_time(change['created_at'])}"
    )
    if change["note"]:
        st.write(f"Note: {plain(change['note'])}")
    for reason in change["reasons"]:
        st.write(f"Reason: {plain(reason)}")
    for number, round_ in enumerate(change["rounds"], start=1):
        with st.expander(f"Round {round_['number']}", expanded=number == len(change["rounds"])):
            _show_round(round_)
    if curator:
        _decide(api, change)


def _show_round(round_: dict[str, Any]) -> None:
    """The proposal of one round and the result of each check."""
    if round_["error"]:
        st.error(plain(round_["error"]))
    proposal = round_["proposal"]
    if proposal is None:
        return
    st.write(plain(proposal["rationale"]))
    st.code(proposal["turtle"], language="turtle")
    st.code(proposal["sparql"], language="sparql")
    st.dataframe(
        [
            {
                "Check": check["name"],
                "Result": "passed" if check["passed"] else "failed",
                "Messages": "; ".join(check["messages"]),
            }
            for check in round_["checks"]
        ],
        hide_index=True,
    )


def _decide(api: Api, change: dict[str, Any]) -> None:
    """The decisions that the current status allows. The API refuses any other one."""
    url = f"/ontology/changes/{change['id']}"
    if change["status"] == "verified":
        if st.button("Approve", type="primary", key="approve"):
            api.post(f"{url}/approve")
            finish("The change is approved. Publish it to use it.")
        reason = st.text_input("Reason for a rejection", key="reject_reason")
        if st.button("Reject", key="reject"):
            api.post(f"{url}/reject", json={"reason": reason})
            finish("The change is rejected.")
    elif change["status"] == "approved" and st.button("Publish", type="primary", key="publish"):
        with st.spinner("Checking again and publishing ..."):
            published = api.post(f"{url}/publish")
        finish(f"Published as version {published['published_version']}.")


def _show_versions(api: Api, curator: bool) -> None:
    versions = {version["number"]: version for version in api.get("/ontology/versions")}
    st.dataframe(
        [
            {
                "Number": v["number"],
                "Version": v["version_info"],
                "Active": v["is_active"],
                "Author": v["author"],
                "Date (UTC)": short_time(v["created_at"]),
                "Message": v["message"],
            }
            for v in versions.values()
        ],
        hide_index=True,
    )
    if len(versions) > 1:
        _compare(api, sorted(versions))
        others = [number for number, v in versions.items() if not v["is_active"]]
        if curator:
            with st.expander("Use another version"):
                number = st.selectbox("Version", others, key="activate_number")
                if st.button("Make it active", key="activate"):
                    api.post(f"/ontology/versions/{number}/activate")
                    finish(f"Version {number} is active.")
    with st.expander("History"):
        st.dataframe(api.get("/ontology/versions/history"), hide_index=True)


def _compare(api: Api, numbers: list[int]) -> None:
    st.subheader("Compare two versions")
    left, right = st.columns(2)
    old = left.selectbox("From", numbers, index=len(numbers) - 2, key="diff_from")
    new = right.selectbox("To", numbers, index=len(numbers) - 1, key="diff_to")
    diff = api.get("/ontology/versions/diff", **{"from": old, "to": new})
    if not diff["terms"]:
        st.write("The versions are the same.")
    for term in diff["terms"]:
        lines = [f"- {line}" for line in term["removed"]] + [f"+ {line}" for line in term["added"]]
        st.write(f"**{plain(term['term'])}**")
        st.code("\n".join(lines), language="diff")
