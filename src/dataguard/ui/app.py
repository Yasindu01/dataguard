"""The Streamlit user interface. Run with ``streamlit run src/dataguard/ui/app.py``.

The user logs in once; the token is kept in the session (never the password) and sent with
every call to the API. When the token expires, the page asks for a new login. The menu shows
only the pages that the role may use; the API checks every call again.
"""

from collections.abc import Callable

import streamlit as st

from dataguard.config import load_settings
from dataguard.ui.api_client import (
    Api,
    ApiError,
    NotLoggedInError,
    fetch_health,
    fetch_me,
    log_in,
)
from dataguard.ui.common import MANAGE_USERS, Me, may, plain, show_message
from dataguard.ui.views import assessments, datasets, mapping, ontology, users


def show_app() -> None:
    """Show the login, or the page that the user chose."""
    st.set_page_config(page_title="DataGuard", layout="wide")
    st.title("DataGuard")
    api_url = load_settings().api_url
    try:
        health = fetch_health(api_url)
        if "token" not in st.session_state:
            st.write("Quality checks for e-commerce datasets, based on a domain ontology.")
            show_login_form(api_url)
            return
        me = fetch_me(api_url, st.session_state["token"])
        page = show_menu(me, health)
        show_message()
        page(Api(api_url, st.session_state["token"]), me)
    except NotLoggedInError as error:
        st.session_state.clear()
        st.warning(str(error))
        show_login_form(api_url)
    except ApiError as error:
        st.error(plain(error))


def show_login_form(api_url: str) -> None:
    """Ask for the user name and password, and keep the token."""
    with st.form("login"):
        username = st.text_input("User name")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in")
    if submitted:
        try:
            st.session_state["token"] = log_in(api_url, username, password)
        except ApiError as error:
            st.error(plain(error))
            return
        st.rerun()


def show_menu(me: Me, health: dict[str, str]) -> Callable[[Api, Me], None]:
    """Show who is logged in and the pages of their role. Return the chosen page."""
    pages: dict[str, Callable[[Api, Me], None]] = {
        "Datasets": datasets.show,
        "Mapping": mapping.show,
        "Assessments": assessments.show,
        "Ontology": ontology.show,
    }
    if may(me, MANAGE_USERS):
        pages["Users"] = users.show
    with st.sidebar:
        st.write(f"Logged in as {plain(me['username'])} ({me['role']})")
        chosen = st.radio("Page", list(pages), key="page")
        st.caption(f"Ontology version {plain(health['ontology_version'])}")
        if st.button("Log out", key="log_out"):
            st.session_state.clear()
            st.rerun()
    return pages[chosen]


show_app()
