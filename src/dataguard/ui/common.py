"""Small helpers shared by the pages."""

import re
from typing import Any

import streamlit as st

from dataguard.ui.api_client import Api

# The names of the actions in the access matrix of the API (GET /auth/me lists them).
MANAGE_USERS = "manage users"
CHANGE_ONTOLOGY = "change ontology"
WORK_WITH_DATA = "work with data"

Me = dict[str, Any]

MARKDOWN = re.compile(r"([\\`*_{}\[\]()<>#+\-.!|$~:&])")


def plain(text: object) -> str:
    """Escape Markdown, so that text from data or from a model is shown as it is.

    Without this, a file name or a cell could put a link or a picture on the page.
    """
    return MARKDOWN.sub(r"\\\1", " ".join(str(text).split()))


def may(me: Me, action: str) -> bool:
    """Tell whether the user may do an action. The API checks it again on every call."""
    return action in me["actions"]


def finish(message: str) -> None:
    """Keep a success message and draw the page again with the new data."""
    st.session_state["message"] = message
    st.rerun()


def show_message() -> None:
    """Show the message of the last action once."""
    message = st.session_state.pop("message", None)
    if message is not None:
        st.success(plain(message))


def choose_dataset(api: Api, key: str) -> dict[str, Any] | None:
    """Let the user choose a dataset. Return None when there is none yet."""
    datasets = {d["id"]: d for d in api.get("/datasets")}
    if not datasets:
        st.info("There is no dataset yet.")
        return None
    chosen = st.selectbox(
        "Dataset",
        list(datasets),
        format_func=lambda i: f"{datasets[i]['name']} ({short_time(datasets[i]['uploaded_at'])})",
        key=key,
    )
    return datasets[chosen]


def short_time(value: str | None) -> str:
    """``2026-01-31T10:24:00.123+00:00`` becomes ``2026-01-31 10:24``."""
    return "" if value is None else value[:16].replace("T", " ")


def percent(value: float | None) -> str:
    """A score as a percentage."""
    return "n/a" if value is None else f"{value:.1%}"
