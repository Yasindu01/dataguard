"""The refinement loop and the ontology versions, used through the API."""

import pytest
from fastapi.testclient import TestClient

from dataguard.adapters.llm.fake import FakeLLM
from dataguard.api import app as app_module
from dataguard.api.app import create_app
from dataguard.config import load_settings
from dataguard.services.reasoner import java_is_available
from tests.integration.conftest import PASSWORD, USERS, auth_headers, test_environment
from tests.integration.test_datasets_api import upload
from tests.integration.test_runs_api import assessed
from tests.unit.refinement import proposals

pytestmark = pytest.mark.skipif(not java_is_available(), reason="HermiT needs Java")

COUPON_ANSWER = proposals.answer(
    turtle=proposals.COUPON.turtle,
    sparql=proposals.COUPON.sparql,
    positive=proposals.COUPON.positive_example,
    negative=proposals.COUPON.negative_example,
)


@pytest.fixture
def api(tmp_path, monkeypatch):
    """Build an API whose language model gives the prepared ``answers``."""

    def make(answers):
        llm = FakeLLM(answers, retries=0)
        monkeypatch.setattr(app_module, "create_llm_client", lambda settings: llm)
        application = create_app(load_settings(test_environment(tmp_path)))
        for username, role in USERS.items():
            if username != "root":
                application.state.user_service.create(username, PASSWORD, role)
        return application

    return make


def as_user(application, username):
    return TestClient(application, headers=auth_headers(application, username))


def test_propose_approve_publish_compare_and_roll_back(api):
    application = api([proposals.answer()])
    curator = as_user(application, "cora")
    viewer = as_user(application, "vic")
    base = viewer.get("/health").json()["ontology_version"]

    change = curator.post(
        "/ontology/changes",
        json={"question": proposals.GIFT_CARD_QUESTION, "note": "for finance"},
    ).json()
    assert change["status"] == "verified"
    assert [c["name"] for c in change["rounds"][0]["checks"]][0] == "syntax"
    assert viewer.get(f"/ontology/changes/{change['id']}").json() == change

    curator.post(f"/ontology/changes/{change['id']}/approve")
    published = curator.post(f"/ontology/changes/{change['id']}/publish").json()

    assert published["status"] == "published"
    assert published["approved_by"] == "cora"
    new_version = viewer.get("/health").json()["ontology_version"]
    assert new_version != base
    versions = viewer.get("/ontology/versions").json()
    assert [(v["number"], v["is_active"]) for v in versions] == [(2, True), (1, False)]
    assert "dg:GiftCardPayment" in viewer.get("/ontology/versions/2").text
    diff = viewer.get("/ontology/versions/diff", params={"from": 1, "to": 2}).json()
    assert "dg:GiftCardPayment" in [term["term"] for term in diff["terms"]]

    rollback = curator.post("/ontology/versions/1/activate")

    assert rollback.status_code == 200
    assert viewer.get("/health").json()["ontology_version"] == base
    history = viewer.get("/ontology/versions/history").json()
    assert [(e["version_number"], e["activated_by"]) for e in history] == [
        (1, "cora"),
        (2, "cora"),
        (1, "system"),
    ]


def test_a_verified_change_cannot_be_published_before_approval(api):
    application = api([proposals.answer()])
    curator = as_user(application, "cora")
    change = curator.post("/ontology/changes", json={"question": "Which orders?"}).json()

    response = curator.post(f"/ontology/changes/{change['id']}/publish")

    assert response.status_code == 409
    assert "from 'verified' to 'published'" in response.json()["detail"]
    assert len(curator.get("/ontology/versions").json()) == 1


def test_a_rejected_change_with_all_reasons(api):
    application = api([proposals.answer(turtle=proposals.MALFORMED.turtle)] * 3)

    change = (
        as_user(application, "cora")
        .post("/ontology/changes", json={"question": proposals.GIFT_CARD_QUESTION})
        .json()
    )

    assert change["status"] == "rejected"
    assert len(change["rounds"]) == 3
    assert change["reasons"][-1] == "still failing after 3 round(s)"


def test_the_curator_rejects_a_change(api):
    application = api([proposals.answer()])
    curator = as_user(application, "cora")
    change = curator.post("/ontology/changes", json={"question": "Which orders?"}).json()

    rejected = curator.post(
        f"/ontology/changes/{change['id']}/reject", json={"reason": "not needed"}
    ).json()

    assert rejected["reasons"] == ["rejected by cora: not needed"]
    assert curator.get("/ontology/changes/unknown").status_code == 404


def test_an_unmapped_column_is_sent_to_the_loop(api):
    application = api([COUPON_ANSWER])
    analyst = as_user(application, "ann")
    dataset = upload(analyst, {"orders.csv": b"order_id,coupon\n1,SPRING25\n2,VIP10\n"}).json()
    mapping = {
        "files": [
            {
                "file": "orders.csv",
                "entities": [
                    {
                        "name": "order",
                        "target_class": "schema:Order",
                        "properties": [{"column": "order_id", "property": "schema:orderNumber"}],
                    }
                ],
            }
        ]
    }
    analyst.put(f"/datasets/{dataset['id']}/mapping", json=mapping)
    curator = as_user(application, "cora")
    request = {"dataset_id": dataset["id"], "file": "orders.csv", "column": "coupon"}

    change = curator.post("/ontology/changes/from-column", json=request)
    mapped = curator.post("/ontology/changes/from-column", json={**request, "column": "order_id"})

    assert change.status_code == 201
    assert change.json()["trigger"] == "unmapped_column"
    assert change.json()["status"] == "verified"
    assert mapped.status_code == 422


def test_saved_runs_keep_the_ontology_version_they_were_made_with(api):
    application = api([proposals.answer()])
    analyst = as_user(application, "ann")
    curator = as_user(application, "cora")
    _, before = assessed(analyst)
    change = curator.post("/ontology/changes", json={"question": "Which orders?"}).json()
    curator.post(f"/ontology/changes/{change['id']}/approve")
    curator.post(f"/ontology/changes/{change['id']}/publish")

    dataset_id = before["dataset_id"]
    after = analyst.post(f"/datasets/{dataset_id}/assess").json()

    assert before["ontology_version"] != after["ontology_version"]
    assert (
        analyst.get(f"/runs/{before['id']}").json()["ontology_version"]
        == (before["ontology_version"])
    )
