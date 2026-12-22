"""Page: manage users (Admin only)."""

import streamlit as st

from dataguard.ui.api_client import Api
from dataguard.ui.common import Me, finish, short_time

ROLES = ["viewer", "analyst", "curator", "admin"]


def show(api: Api, me: Me) -> None:
    """List the users, create one, change a role, deactivate a user."""
    st.header("Users")
    users = {user["username"]: user for user in api.get("/users")}
    st.dataframe(
        [
            {
                "User name": u["username"],
                "Role": u["role"],
                "Active": u["is_active"],
                "Created (UTC)": short_time(u["created_at"]),
            }
            for u in users.values()
        ],
        hide_index=True,
    )
    _create(api)
    _change(api, [name for name, user in users.items() if user["is_active"]])


def _create(api: Api) -> None:
    st.subheader("Create a user")
    with st.form("new_user"):
        username = st.text_input("User name", key="new_username")
        password = st.text_input(
            "Password (10 to 72 characters)", type="password", key="new_password"
        )
        role = st.selectbox("Role", ROLES, key="new_role")
        submitted = st.form_submit_button("Create", key="create_user")
    if submitted:
        api.post("/users", json={"username": username, "password": password, "role": role})
        st.session_state.pop("new_password", None)  # never keep a password in the session
        finish(f"Created {username} with the role {role}.")


def _change(api: Api, active: list[str]) -> None:
    st.subheader("Change a user")
    username = st.selectbox("User", active, key="changed_user")
    role = st.selectbox("New role", ROLES, key="changed_role")
    if st.button("Change the role", key="change_role"):
        api.put(f"/users/{username}/role", {"role": role})
        finish(f"{username} now has the role {role}.")
    sure = st.checkbox("Yes, stop this user from logging in", key="sure_user")
    if st.button("Deactivate", disabled=not sure, key="deactivate"):
        api.post(f"/users/{username}/deactivate")
        st.session_state.pop("sure_user", None)  # ask again for the next one
        finish(f"{username} is deactivated.")
