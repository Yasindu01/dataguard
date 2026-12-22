"""The pages of the user interface, used like a person would, with the real API in memory."""

import json

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from dataguard.adapters.llm.fake import FakeLLM
from dataguard.api import app as app_module
from dataguard.services.reasoner import java_is_available
from dataguard.ui import api_client
from tests.conftest import FIXTURES_DIR, ROOT
from tests.integration.conftest import PASSWORD, auth_headers
from tests.integration.test_datasets_api import (
    DIRTY_FILES,
    read_mapping_file,
    upload,
    upload_dirty_files,
)
from tests.integration.test_runs_api import assessed
from tests.unit.matching.test_link_direction import olist_shaped_tables
from tests.unit.refinement import proposals

APP_FILE = str(ROOT / "src" / "dataguard" / "ui" / "app.py")


@pytest.fixture
def llm(monkeypatch):
    """The language model of the API. A test appends its answers to ``llm._answers``."""
    model = FakeLLM(retries=0)
    monkeypatch.setattr(app_module, "create_llm_client", lambda settings: model)
    return model


@pytest.fixture
def open_page(llm, app, monkeypatch):
    """Open a page as a user. Every call of the page goes to the API in memory."""
    monkeypatch.setattr(api_client, "_client", lambda url, transport=None: TestClient(app))

    def start(username: str, page: str) -> AppTest:
        screen = AppTest.from_file(APP_FILE, default_timeout=60)
        screen.session_state["token"] = auth_headers(app, username)["Authorization"][7:]
        screen.run()
        screen.sidebar.radio(key="page").set_value(page).run()
        assert not screen.exception
        return screen

    return start


def click(screen: AppTest, key: str) -> None:
    screen.button(key=key).click().run()
    assert not screen.exception


def texts(screen: AppTest) -> str:
    """Everything that is written on the page, without the escape characters."""
    parts = [*screen.markdown, *screen.info, *screen.error, *screen.warning, *screen.success]
    parts += [*screen.caption]
    return "\n".join(str(p.value) for p in parts).replace("\\", "")


def test_log_in_and_see_the_pages_of_the_role(app, open_page):
    screen = AppTest.from_file(APP_FILE, default_timeout=60).run()
    screen.text_input[0].input("ann")
    screen.text_input[1].input(PASSWORD)
    screen.button[0].click().run()

    assert "Logged in as ann (analyst)" in texts(screen)
    assert screen.sidebar.radio(key="page").options == [
        "Datasets",
        "Mapping",
        "Assessments",
        "Ontology",
    ]
    assert open_page("root", "Users").sidebar.radio(key="page").options[-1] == "Users"


def test_from_upload_to_the_summary_of_the_report(open_page):
    screen = open_page("ann", "Datasets")
    screen.text_input(key="dataset_name").input("My shop")
    for name in DIRTY_FILES:
        content = (FIXTURES_DIR / name).read_bytes()
        screen.file_uploader(key="dataset_files").upload(name, content, "text/csv")
    click(screen, "upload_button")
    assert "Uploaded My shop" in texts(screen)
    assert screen.dataframe[0].value["Name"].tolist() == ["My shop"]

    screen.sidebar.radio(key="page").set_value("Mapping").run()
    assert "no mapping yet" in texts(screen)
    click(screen, "propose")
    assert "needs review" in texts(screen)
    click(screen, "confirm")
    assert "Version 2: **confirmed**" in texts(screen)

    screen.sidebar.radio(key="page").set_value("Assessments").run()
    click(screen, "assess")
    assert "revenue reporting: FAIL" in texts(screen)
    assert len(screen.dataframe[0].value) == 19

    click(screen, "explain")
    assert "The overall score is 92.7%." in texts(screen)
    assert "Written from a template" in texts(screen)

    click(screen, "prepare")
    assert len(screen.get("download_button")) == 1

    screen.checkbox(key="sure_run").check().run()
    click(screen, "delete_run")
    assert "There is no assessment yet." in texts(screen)

    screen.sidebar.radio(key="page").set_value("Datasets").run()
    screen.checkbox(key="sure_dataset").check().run()
    click(screen, "delete_dataset_button")
    assert "There is no dataset yet." in texts(screen)


def test_an_incomplete_upload_is_explained(open_page):
    screen = open_page("ann", "Datasets")

    click(screen, "upload_button")

    assert "Give a name and at least one CSV file." in texts(screen)


def column_box(screen: AppTest, column: str):
    return next(box for box in screen.selectbox if box.label == f"Meaning of {column}")


def test_the_choices_of_the_analyst_are_checked_before_they_can_be_confirmed(client, open_page):
    upload_dirty_files(client)
    screen = open_page("ann", "Mapping")
    click(screen, "propose")
    assert screen.button(key="check_choices").disabled

    column_box(screen, "stat").set_value("unmap").run()

    assert screen.button(key="confirm").disabled
    click(screen, "check_choices")
    assert "Your choices passed the checks" in texts(screen)
    assert "your choice" in texts(screen)
    assert not screen.button(key="confirm").disabled
    assert column_box(screen, "stat").options[0] == "not mapped"

    column_box(screen, "stat").set_value("reset").run()
    click(screen, "check_choices")
    assert column_box(screen, "stat").options[0] != "not mapped"


def test_a_refused_choice_shows_the_reason_and_changes_nothing(client, open_page):
    upload_dirty_files(client)
    screen = open_page("ann", "Mapping")
    click(screen, "propose")
    box, number = next(
        (box, number)
        for box in screen.selectbox
        if box.label.startswith("Meaning of")
        for number, option in enumerate(box.options)
        if "fails: range" in option
    )

    box.select_index(number).run()
    click(screen, "check_choices")

    assert "is not possible for column" in texts(screen)


def test_the_reason_of_a_review_mark_is_shown_under_the_column(client, open_page):
    tables = olist_shaped_tables()
    upload(client, {name: table.to_csv(index=False).encode() for name, table in tables.items()})
    screen = open_page("ann", "Mapping")
    click(screen, "propose")

    assert "orders.csv and customers.csv are one-to-one" in texts(screen)


def test_edit_the_mapping_as_json(client, open_page):
    dataset_id = upload_dirty_files(client)
    client.put(f"/datasets/{dataset_id}/mapping", json=read_mapping_file())
    screen = open_page("ann", "Mapping")

    screen.text_area[0].input("{ not json").run()
    click(screen, "save_json")
    assert "This is not correct JSON" in texts(screen)

    screen.text_area[0].input(json.dumps(read_mapping_file())).run()
    click(screen, "save_json")
    assert "Version 2: **confirmed**" in texts(screen)


def test_a_mapping_without_a_proposal_is_shown_as_a_table(client, open_page):
    dataset_id = upload_dirty_files(client)
    client.put(f"/datasets/{dataset_id}/mapping", json=read_mapping_file())
    screen = open_page("ann", "Mapping")

    table = screen.dataframe[0].value
    assert list(table.columns) == ["File", "Column", "Meaning", "Link to"]
    rows = {tuple(row) for row in table.itertuples(index=False)}
    orders, items = "orders_dirty.csv", "order_items_dirty.csv"
    assert (orders, "ord_id", "order number of order", "") in rows
    assert (orders, "cust", "identifier of person, linked from order by customer", "") in rows
    assert (orders, "stat", 'the value "cancelled" means cancelled order', "") in rows
    assert (items, "ord_id", "ordered item", "orders_dirty.csv, column ord_id") in rows
    assert not screen.json
    assert screen.button(key="save_json")  # the editor is still there

    assert screen.dataframe[0].value.equals(open_page("vic", "Mapping").dataframe[0].value)


def test_a_new_assessment_is_selected_when_it_is_ready(client, open_page):
    _, old = assessed(client)
    files = {name: (FIXTURES_DIR / name).read_bytes() for name in DIRTY_FILES}
    dataset_id = upload(client, files, "Second shop").json()["id"]
    client.put(f"/datasets/{dataset_id}/mapping", json=read_mapping_file())
    screen = open_page("ann", "Assessments")
    screen.selectbox(key="run").set_value(old["id"]).run()
    screen.selectbox(key="assess_dataset").set_value(dataset_id).run()

    click(screen, "assess")

    new = client.get("/runs").json()[0]
    assert new["dataset_id"] == dataset_id
    assert screen.session_state["run"] == new["id"]
    # The browser keeps its old choice unless the page sends the new one.
    assert screen.selectbox(key="run").proto.set_value
    screen.run()
    assert screen.selectbox(key="run").value == new["id"]


def test_a_viewer_reads_but_gets_no_buttons(client, open_page):
    dataset_id, _ = assessed(client)
    client.post(f"/datasets/{dataset_id}/mapping/propose")

    for page in ("Datasets", "Mapping", "Assessments", "Ontology"):
        screen = open_page("vic", page)
        assert not screen.error or page == "Assessments"  # a FAIL verdict is a red box
        keys = {button.key for button in screen.button}
        assert keys <= {"log_out", "prepare"}


def test_only_the_author_of_a_run_can_delete_it(app, client, open_page):
    assessed(client)
    app.state.user_service.create("bob", PASSWORD, "analyst")

    assert "delete_run" in {b.key for b in open_page("ann", "Assessments").button}
    assert "delete_run" not in {b.key for b in open_page("bob", "Assessments").button}


def test_a_summary_of_the_model_is_shown_as_plain_text(llm, client, open_page):
    _, run = assessed(client)
    facts = [
        {"fact": "F1", "text": "The data gets *92.7%* overall."},
        {"fact": "F2", "text": "Delivery performance analysis gets FAIL."},
        {"fact": "F3", "text": "Revenue reporting gets FAIL."},
    ]
    wrong = [{**facts[0], "text": "The data gets 99%."}, *facts[1:]]
    llm._answers += [{"sentences": wrong}, {"sentences": facts}]
    screen = open_page("ann", "Assessments")

    click(screen, "explain")

    written = [m.value for m in screen.markdown]
    assert any(r"\*92\.7%\*" in value for value in written)
    assert "every sentence was checked" in texts(screen)
    assert "the number 99% is not in F1" in texts(screen)


def test_a_failed_run_shows_its_error(app, client, open_page):
    _, run = assessed(client)
    runs = app.state.assessment_service._runs
    stored = runs.get(run["id"])
    stored.status, stored.error = "failed", "lift: broken"
    runs.update(stored)

    assert "This run is failed: lift: broken" in texts(open_page("vic", "Assessments"))


@pytest.mark.skipif(not java_is_available(), reason="HermiT needs Java")
def test_a_curator_proposes_publishes_compares_and_goes_back(llm, open_page):
    llm._answers.append(proposals.answer())
    screen = open_page("cora", "Ontology")
    assert "No change was proposed yet." in texts(screen)

    screen.text_input(key="question").input(proposals.GIFT_CARD_QUESTION).run()
    click(screen, "ask")
    assert "The request is verified." in texts(screen)
    assert "dg:GiftCardPayment" in screen.code[0].value
    click(screen, "approve")
    click(screen, "publish")
    assert "Published as version 2." in texts(screen)

    screen.radio(key="part").set_value("Versions").run()
    assert screen.dataframe[0].value["Number"].tolist() == [2, 1]
    assert "dg:GiftCardPayment" in texts(screen)
    assert any(code.value.startswith("+ ") for code in screen.code)
    click(screen, "activate")
    assert "Version 1 is active." in texts(screen)


@pytest.mark.skipif(not java_is_available(), reason="HermiT needs Java")
def test_a_curator_rejects_a_change(llm, open_page):
    llm._answers.append(proposals.answer())
    screen = open_page("cora", "Ontology")
    screen.text_input(key="question").input(proposals.GIFT_CARD_QUESTION).run()
    click(screen, "ask")

    screen.text_input(key="reject_reason").input("not needed").run()
    click(screen, "reject")

    assert "Reason: rejected by cora: not needed" in texts(screen)


def test_a_curator_starts_from_a_column(client, open_page):
    dataset_id = upload_dirty_files(client)
    client.put(f"/datasets/{dataset_id}/mapping", json=read_mapping_file())
    screen = open_page("cora", "Ontology")
    screen.radio(key="start_from").set_value("A column without a meaning").run()

    screen.text_input(key="column_name").input("ord_id").run()
    click(screen, "ask")

    assert screen.error  # the column already has a meaning


def test_the_admin_manages_users(app, open_page):
    screen = open_page("root", "Users")

    screen.text_input(key="new_username").input("dora")
    screen.text_input(key="new_password").input("short")
    click(screen, "create_user")
    assert "password: " in texts(screen)

    screen.text_input(key="new_username").input("dora")
    screen.text_input(key="new_password").input("a long password")
    click(screen, "create_user")
    assert "Created dora with the role viewer." in texts(screen)
    assert "new_password" not in screen.session_state or not screen.session_state["new_password"]

    screen.selectbox(key="changed_user").set_value("dora")
    screen.selectbox(key="changed_role").set_value("curator")
    click(screen, "change_role")
    assert app.state.user_service.get("dora").role == "curator"

    screen.selectbox(key="changed_user").set_value("dora")
    screen.checkbox(key="sure_user").check().run()
    click(screen, "deactivate")
    assert not app.state.user_service.get("dora").is_active


def test_an_expired_login_on_a_page_asks_for_a_new_login(app, open_page):
    screen = open_page("ann", "Datasets")
    app.state.user_service.deactivate("ann")

    screen.run()

    assert "Your login has expired" in texts(screen)
    assert "token" not in screen.session_state
