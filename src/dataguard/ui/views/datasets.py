"""Page: upload, list and delete datasets."""

import streamlit as st

from dataguard.ui.api_client import Api
from dataguard.ui.common import WORK_WITH_DATA, Me, choose_dataset, finish, may, short_time


def show(api: Api, me: Me) -> None:
    """List the datasets. An Analyst can also upload and delete."""
    st.header("Datasets")
    rows = [
        {
            "Name": dataset["name"],
            "Uploaded (UTC)": short_time(dataset["uploaded_at"]),
            "Files": ", ".join(f["name"] for f in dataset["files"]),
            "Rows": sum(f["row_count"] for f in dataset["files"]),
        }
        for dataset in api.get("/datasets")
    ]
    if rows:
        st.dataframe(rows, hide_index=True)
    else:
        st.info("There is no dataset yet.")
    if may(me, WORK_WITH_DATA):
        _upload(api)
        if rows:
            _delete(api)


def _upload(api: Api) -> None:
    st.subheader("Upload a dataset")
    with st.form("upload"):
        name = st.text_input("Name", key="dataset_name")
        files = st.file_uploader(
            "CSV files", type="csv", accept_multiple_files=True, key="dataset_files"
        )
        submitted = st.form_submit_button("Upload", key="upload_button")
    if submitted:
        if not name or not files:
            st.error("Give a name and at least one CSV file.")
            return
        api.upload("/datasets", name, [(file.name, file.getvalue()) for file in files])
        finish(f"Uploaded {name}. Next: propose a mapping.")


def _delete(api: Api) -> None:
    with st.expander("Delete a dataset"):
        dataset = choose_dataset(api, "delete_dataset")
        sure = st.checkbox("Yes, delete it with its files, mappings and runs", key="sure_dataset")
        if st.button("Delete", disabled=not sure, key="delete_dataset_button") and dataset:
            api.delete(f"/datasets/{dataset['id']}")
            st.session_state.pop("sure_dataset", None)  # ask again for the next one
            finish(f"Deleted {dataset['name']}.")
