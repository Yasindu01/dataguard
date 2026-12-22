import json

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FIXTURES_DIR

DIRTY_FILES = ("orders_dirty.csv", "order_items_dirty.csv")
MEGABYTE = 1024 * 1024


def upload(client: TestClient, files: dict[str, bytes], name: str = "My shop"):
    parts = [("files", (file_name, content, "text/csv")) for file_name, content in files.items()]
    return client.post("/datasets", files=parts, data={"name": name})


def upload_dirty_files(client: TestClient) -> str:
    files = {name: (FIXTURES_DIR / name).read_bytes() for name in DIRTY_FILES}
    return upload(client, files).json()["id"]


def read_mapping_file() -> dict:
    return json.loads((FIXTURES_DIR / "mapping_synthetic.json").read_text(encoding="utf-8"))


def test_upload_list_read_and_delete(client, tmp_path):
    response = upload(client, {"a.csv": b"id,x\n1,2\n3,4\n"})

    assert response.status_code == 201
    dataset = response.json()
    assert dataset["name"] == "My shop"
    assert dataset["files"] == [{"name": "a.csv", "row_count": 2, "column_count": 2}]
    assert client.get("/datasets").json() == [dataset]
    assert client.get(f"/datasets/{dataset['id']}").json() == dataset

    assert client.delete(f"/datasets/{dataset['id']}").status_code == 204
    assert client.get("/datasets").json() == []
    assert list((tmp_path / "datasets").iterdir()) == []


def test_validation_of_the_dirty_files(client):
    dataset_id = upload_dirty_files(client)
    expected = json.loads((FIXTURES_DIR / "expected_violations.json").read_text(encoding="utf-8"))

    assert (
        client.put(f"/datasets/{dataset_id}/mapping", json=read_mapping_file()).status_code == 200
    )
    response = client.post(f"/datasets/{dataset_id}/validate")

    assert response.status_code == 200
    result = response.json()
    found = {(v["source_file"], v["source_row"], v["constraint_id"]) for v in result["violations"]}
    assert found == {(v["file"], v["row"], v["constraint"]) for v in expected["violations"]}
    assert result["unresolved_links"] == []


def test_the_choices_of_the_analyst_are_checked(client):
    url = f"/datasets/{upload_dirty_files(client)}/mapping/propose"
    unmapped = {"file": "orders_dirty.csv", "column": "stat"}
    wrong = {**unmapped, "property": "schema:orderDate", "target_class": "schema:Order"}

    proposal = client.post(url, json={"choices": [unmapped]})
    refused = client.post(url, json={"choices": [wrong]})

    assert proposal.status_code == 201
    stat = next(c for c in proposal.json()["details"]["columns"] if c["column"] == "stat")
    assert stat["chosen"] is None and not stat["needs_review"]
    assert proposal.json()["details"]["choices"][0]["column"] == "stat"
    assert refused.status_code == 422
    assert "is not possible for column 'stat'" in refused.json()["detail"]


def test_saving_a_mapping_again_creates_a_new_version(client):
    url = f"/datasets/{upload_dirty_files(client)}/mapping"

    assert client.put(url, json=read_mapping_file()).json()["version"] == 1
    assert client.put(url, json=read_mapping_file()).json()["version"] == 2
    latest = client.get(url).json()
    assert latest["version"] == 2
    assert latest["mapping"]["files"][0]["file"] == "orders_dirty.csv"


def test_mapping_that_does_not_fit_is_refused_and_not_saved(client):
    url = f"/datasets/{upload_dirty_files(client)}/mapping"
    mapping = read_mapping_file()
    mapping["files"][0]["entities"][0]["target_class"] = "schema:Car"

    response = client.put(url, json=mapping)

    assert response.status_code == 422
    assert "schema:Car" in response.json()["detail"]
    assert client.get(url).status_code == 404


def test_validation_without_a_mapping(client):
    response = client.post(f"/datasets/{upload_dirty_files(client)}/validate")

    assert response.status_code == 404
    assert "no mapping" in response.json()["detail"]


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", ""), ("DELETE", ""), ("GET", "/mapping"), ("PUT", "/mapping"), ("POST", "/validate")],
)
def test_unknown_dataset(client, method, path):
    body = read_mapping_file() if method == "PUT" else None

    assert client.request(method, f"/datasets/unknown{path}", json=body).status_code == 404


@pytest.mark.parametrize(
    ("file_name", "content", "status"),
    [
        ("photo.png", b"\x89PNG", 415),
        ("photo.csv", b"\x89PNG\r\n\x1a\n\x00\xff", 422),
        ("empty.csv", b"", 422),
        ("long_row.csv", b"id\n1,2\n", 422),
    ],
)
def test_file_that_is_not_csv_is_refused(client, file_name, content, status):
    response = upload(client, {file_name: content})

    assert response.status_code == status
    assert file_name in response.json()["detail"]
    assert client.get("/datasets").json() == []


def test_file_over_50_megabytes_is_refused(client):
    response = upload(client, {"big.csv": b"id\n" + b"1" * 50 * MEGABYTE})

    assert response.status_code == 413
    assert response.json()["detail"] == "'big.csv' is larger than 50 MB"


def test_upload_without_files_is_refused(client):
    assert client.post("/datasets", data={"name": "x"}).status_code == 422


def test_proposed_mapping_must_be_confirmed_before_validation(client):
    dataset_id = upload_dirty_files(client)

    response = client.post(f"/datasets/{dataset_id}/mapping/propose")

    assert response.status_code == 201
    proposed = response.json()
    assert (proposed["version"], proposed["status"]) == (1, "proposed")
    columns = proposed["details"]["columns"]
    assert {c["column"] for c in columns} >= {"ord_dt", "prz"}
    assert all("needs_review" in c and "alternatives" in c for c in columns)
    assert client.get(f"/datasets/{dataset_id}/mapping").json()["status"] == "proposed"

    refused = client.post(f"/datasets/{dataset_id}/validate")
    assert refused.status_code == 409
    assert "Confirm it first" in refused.json()["detail"]

    confirmed = client.put(f"/datasets/{dataset_id}/mapping", json=proposed["mapping"])
    assert (confirmed.json()["version"], confirmed.json()["status"]) == (2, "confirmed")
    assert len(client.post(f"/datasets/{dataset_id}/validate").json()["violations"]) == 19


def test_propose_for_an_unknown_dataset(client):
    assert client.post("/datasets/nothing/mapping/propose").status_code == 404
