"""Page: review the proposed mapping of a dataset and confirm it.

The Analyst can choose another concept for a column or leave it unmapped. The choices are sent
back to the matching service, which checks them; this page decides nothing itself.
"""

import json
import re
from typing import Any

import streamlit as st

from dataguard.ui.api_client import Api, ApiError, NotFoundError
from dataguard.ui.common import WORK_WITH_DATA, Me, choose_dataset, finish, may, percent, plain

KEEP, UNMAP, RESET = "keep", "unmap", "reset"
WORD = re.compile(r"[A-Z]?[a-z0-9]+|[A-Z]+")


def show(api: Api, me: Me) -> None:
    """Show the newest mapping of a dataset, and the review when it is a proposal."""
    st.header("Mapping")
    dataset = choose_dataset(api, "mapping_dataset")
    if dataset is None:
        return
    url = f"/datasets/{dataset['id']}/mapping"
    analyst = may(me, WORK_WITH_DATA)
    if analyst and st.button("Propose a mapping", key="propose"):
        with st.spinner("Matching the columns with the ontology ..."):
            api.post(f"{url}/propose")
        finish("A new mapping is proposed. Review it and confirm it.")
    try:
        version = api.get(url)
    except NotFoundError:
        st.info("This dataset has no mapping yet.")
        return

    st.write(f"Version {version['version']}: **{version['status']}**")
    if version["details"] is None:
        _show_table(version["mapping"])
    else:
        _review(api, url, version, analyst)
    if analyst:
        _edit_as_json(api, url, version)


def _show_table(mapping: dict[str, Any]) -> None:
    """Show a mapping that has no proposal details, for example one that was sent as JSON."""
    rows = [
        {"File": file["file"], "Column": column, "Meaning": meaning, "Link to": link}
        for file in mapping["files"]
        for entity in file["entities"]
        for column, meaning, link in _entity_rows(entity, file["entities"])
    ]
    st.dataframe(rows, hide_index=True)
    st.caption("Columns that are not in this table are not used.")


def _entity_rows(
    entity: dict[str, Any], entities: list[dict[str, Any]]
) -> list[tuple[str, str, str]]:
    """The column, meaning and link of everything one entity takes from its file."""
    kind = _words(entity["target_class"])
    linked = "".join(
        f", linked from {_words(other['target_class'])} by {_words(link['property'])}"
        for other in entities
        for link in other["links"]
        if link["entity"] == entity["name"]
    )
    rows = [
        (p["column"], f"{_words(p['property'])} of {kind}{linked}", "")
        for p in entity["properties"]
    ]
    key = entity["key_column"]
    if key and key not in {p["column"] for p in entity["properties"]}:
        rows.append((key, f"key of {kind}{linked}", ""))
    rows += [
        (v["column"], f'the value "{v["value"]}" means {_words(v["target_class"])}', "")
        for v in entity["value_classes"]
    ]
    rows += [
        (k["column"], _words(k["property"]), f"{k['file']}, column {k['key_column']}")
        for k in entity["foreign_keys"]
    ]
    return rows


def _words(term: str) -> str:
    """``schema:orderNumber`` becomes ``order number``."""
    return " ".join(WORD.findall(term.rpartition(":")[2])).lower()


def _review(api: Api, url: str, version: dict[str, Any], analyst: bool) -> None:
    """Show every column with its match, and let the Analyst change it."""
    details = version["details"]
    earlier = {(c["file"], c["column"]): c for c in details.get("choices", [])}
    choices = []
    for file in details["files"]:
        st.subheader(plain(file["file"]))
        st.write(f"Each row describes: {plain(file['main_class'] or 'nothing known')}")
        for column in details["columns"]:
            if column["file"] == file["file"]:
                old = earlier.get((column["file"], column["column"]))
                choice = _show_column(column, old, analyst, version)
                if choice is not None:
                    choices.append(choice)
    _show_value_classes(details.get("value_classes", []))
    for name, note in details["llm_notes"].items():
        st.caption(f"Language model, {plain(name)}: {plain(note)}")
    if not analyst:
        return

    new = {(c["file"], c["column"]): c for c in choices}
    changed = new != earlier
    left, right = st.columns(2)
    if left.button("Check my choices", disabled=not changed, key="check_choices"):
        api.post(f"{url}/propose", json={"choices": choices})
        finish("Your choices passed the checks. Confirm the mapping to use it.")
    if right.button("Confirm the mapping", disabled=changed, type="primary", key="confirm"):
        api.put(url, version["mapping"])
        finish("The mapping is confirmed. You can now assess the dataset.")


def _show_column(
    column: dict[str, Any],
    earlier: dict[str, Any] | None,
    analyst: bool,
    version: dict[str, Any],
) -> dict[str, Any] | None:
    """Show one column. Return the choice of the Analyst, or None for "as proposed"."""
    name, match, reasons = st.columns([2, 5, 2])
    name.write(f"**{plain(column['column'])}**")
    if column["needs_review"]:
        name.caption(f":orange[**needs review** (confidence {percent(column['confidence'])})]")
    elif earlier is not None:
        name.caption("your choice")
    else:
        name.caption(f"confidence {percent(column['confidence'])}")

    alternatives = column["alternatives"]
    options: list[str | int] = [KEEP, *range(len(alternatives))]
    if column["chosen"] or column["link"]:
        options.append(UNMAP)
    if earlier is not None:
        options.append(RESET)

    def label(option: str | int) -> str:
        if option == KEEP:
            return _current(column)
        if option == UNMAP:
            return "Leave unmapped"
        if option == RESET:
            return "Let DataGuard decide again"
        return _alternative(alternatives[int(option)])

    chosen = match.selectbox(
        f"Meaning of {column['column']}",
        options,
        format_func=label,
        label_visibility="collapsed",
        disabled=not analyst,
        # The version is part of the key, so a new proposal starts with nothing changed.
        key=f"choice_{version['dataset_id']}_{version['version']}"
        f"_{column['file']}_{column['column']}",
    )
    with reasons.popover("Why?"):
        _show_reasons(column)
    if column.get("review_reason") and column["needs_review"]:
        st.caption(f":orange[{plain(column['review_reason'])}]")
    place = {"file": column["file"], "column": column["column"]}
    nothing = {"property": None, "target_class": None, "via": None}
    if chosen == KEEP:
        return earlier
    if chosen == RESET:
        return None
    if chosen == UNMAP:
        return place | nothing
    candidate = alternatives[int(chosen)]
    return place | {key: candidate[key] for key in nothing}


def _current(column: dict[str, Any]) -> str:
    if column["chosen"]:
        return str(column["chosen"]["description"])
    if column["link"]:
        link = column["link"]
        return f"link to {link['file']} ({link['key_column']}) by {link['property']}"
    return "not mapped"


def _alternative(candidate: dict[str, Any]) -> str:
    failed = [check["name"] for check in candidate["checks"] if not check["passed"]]
    note = f" - fails: {', '.join(failed)}" if failed else ""
    return f"{candidate['description']} ({percent(candidate['score'])}){note}"


def _show_reasons(column: dict[str, Any]) -> None:
    """The scores and checks of the match and of its alternatives."""
    rows = []
    for candidate in [column["chosen"], *column["alternatives"]]:
        if candidate is not None:
            rows.append(
                {
                    "Concept": candidate["description"],
                    "Name similarity": candidate["embedding_score"],
                    "Language model": candidate["llm_score"],
                    "Checks": "; ".join(
                        f"{'ok' if c['passed'] else 'FAILED'} {c['name']}: {c['detail']}"
                        for c in candidate["checks"]
                    ),
                }
            )
    if column["link"]:
        rows += [{"Concept": "link", "Checks": c["detail"]} for c in column["link"]["checks"]]
    st.dataframe(rows, hide_index=True)


def _show_value_classes(suggestions: list[dict[str, Any]]) -> None:
    if suggestions:
        st.subheader("Values with a special meaning")
        st.dataframe(
            [
                {
                    "Column": s["column"],
                    "Value": s["value"],
                    "Meaning": s["target_class"],
                    "Reason": s["reason"],
                }
                for s in suggestions
            ],
            hide_index=True,
        )


def _edit_as_json(api: Api, url: str, version: dict[str, Any]) -> None:
    """For everything the choices do not cover, such as date formats."""
    with st.expander("Edit the mapping as JSON"):
        text = st.text_area(
            "Mapping",
            json.dumps(version["mapping"], indent=2),
            height=400,
            key=f"json_{version['dataset_id']}_{version['version']}",
        )
        if st.button("Save and confirm the JSON", key="save_json"):
            try:
                data = json.loads(text)
            except json.JSONDecodeError as error:
                raise ApiError(f"This is not correct JSON: {error}") from error
            api.put(url, data)
            finish("The mapping is confirmed. You can now assess the dataset.")
