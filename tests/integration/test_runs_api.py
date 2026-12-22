from fastapi.testclient import TestClient

from tests.integration.test_datasets_api import read_mapping_file, upload_dirty_files


def assessed(client: TestClient) -> tuple[str, dict]:
    dataset_id = upload_dirty_files(client)
    client.put(f"/datasets/{dataset_id}/mapping", json=read_mapping_file())
    response = client.post(f"/datasets/{dataset_id}/assess")
    assert response.status_code == 201
    return dataset_id, response.json()


def test_assess_then_read_list_and_delete_the_run(client):
    dataset_id, run = assessed(client)

    assert run["status"] == "completed"
    assert run["dataset_id"] == dataset_id
    assert 0 < run["overall_score"] < 1
    assert [r["id"] for r in client.get("/runs").json()] == [run["id"]]

    details = client.get(f"/runs/{run['id']}").json()
    verdicts = {v["profile"]: v["verdict"] for v in details["summary"]["verdicts"]}
    assert verdicts == {"DeliveryPerformanceAnalysis": "FAIL", "RevenueReporting": "FAIL"}
    assert details["dqv_turtle"].startswith("@prefix")

    assert client.delete(f"/runs/{run['id']}").status_code == 204
    assert client.get(f"/runs/{run['id']}").status_code == 404


def test_report_and_exports(client):
    _, run = assessed(client)

    report = client.get(f"/runs/{run['id']}/report.html")
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("text/html")
    assert "Data quality report" in report.text

    for file_format, media_type in (
        ("json", "application/json"),
        ("csv", "text/csv"),
        ("ttl", "text/turtle"),
    ):
        response = client.get(f"/runs/{run['id']}/export", params={"format": file_format})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith(media_type)
        assert f"run-{run['id']}.{file_format}" in response.headers["content-disposition"]
    csv_lines = client.get(f"/runs/{run['id']}/export", params={"format": "csv"}).text.splitlines()
    assert len(csv_lines) == 1 + 19


def test_unknown_export_format_is_refused(client):
    _, run = assessed(client)

    response = client.get(f"/runs/{run['id']}/export", params={"format": "xml"})

    assert response.status_code == 422


def test_assessing_without_a_confirmed_mapping_is_refused(client):
    dataset_id = upload_dirty_files(client)

    assert client.post(f"/datasets/{dataset_id}/assess").status_code == 404

    client.post(f"/datasets/{dataset_id}/mapping/propose")
    refused = client.post(f"/datasets/{dataset_id}/assess")
    assert refused.status_code == 409
    assert "only a proposed mapping" in refused.json()["detail"]
    assert client.get("/runs").json() == []


def test_unknown_run(client):
    assert client.get("/runs/nothing").status_code == 404
    assert client.get("/runs/nothing/report.html").status_code == 404
    assert client.delete("/runs/nothing").status_code == 404


def test_explain_a_run_without_a_model(client, client_as):
    _, run = assessed(client)
    url = f"/runs/{run['id']}"
    assert client.get(url).json()["explanation"] is None

    response = client.post(f"{url}/explanation")

    assert response.status_code == 201
    explanation = response.json()["explanation"]
    assert explanation["source"] == "template"
    text = " ".join(sentence["text"] for sentence in explanation["sentences"])
    assert '"revenue reporting" gets the verdict FAIL' in text
    assert client_as("vic").get(url).json()["explanation"] == explanation
    assert "Written from a template" in client.get(f"{url}/report.html").text


def test_explain_an_unknown_run(client):
    assert client.post("/runs/nothing/explanation").status_code == 404
