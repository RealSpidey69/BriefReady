"""Research suggestions: retrieval, reasons and sources, and the team's choice."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import initialize_database
from app.main import create_app
from app.services.research import Researcher
from app.services.storage import Storage

SHOP = (
    "Hi, I run a small bakery in Pune. I need an online store where customers "
    "can order cakes, pay with UPI, and pick a delivery slot."
)


@pytest.fixture
def researcher(tmp_path):
    path = tmp_path / "kb.sqlite3"
    initialize_database(path)
    return Researcher(Storage(path), web_enabled=False)


@pytest.mark.parametrize(
    ("request_text", "domains"),
    [
        (SHOP, ["Online shop"]),
        (
            "A website for my bakery where people can order cakes and pay online",
            ["Online shop", "Web development"],
        ),
        # One weak word beside a stronger type is not enough.
        ("Portfolio website. I can pay ₹20k.", ["Web development"]),
        ("Design a logo, delivery in two weeks.", ["Branding and design"]),
        ("A dashboard to track orders.", ["Data and ML"]),
        ("A web-app for tasks.", ["Web development"]),
        ("Landing page for my app launch.", ["Web development"]),
        (
            "An app for my cake shop where customers pay with UPI",
            ["Online shop", "Mobile app"],
        ),
        ("Gym members ke liye app chahiye, sirf class timetable", ["Mobile app"]),
        ("A web app for tracking our team's tasks", ["Web development"]),
        ("Please fill in the application form in order to apply", []),
        ("Pay attention to the landing page headline", ["Web development"]),
        ("Create an Android mobile app", ["Mobile app"]),
    ],
)
def test_retrieval_finds_the_right_project_types(researcher, request_text, domains):
    assert [entry.name for entry, _ in researcher._retrieve(request_text)] == domains


def test_a_shop_app_keeps_both_kinds_of_notifications(researcher, tmp_path):
    from app.schemas.domain import SessionCreate

    sid = researcher.storage.create_session(
        SessionCreate(
            original_request="A shopping app for my cake shop where customers "
            "pay with UPI and get delivery updates."
        )
    ).session.id
    titles = [t.title for t in researcher.run(sid).topics]
    assert "Order notifications" in titles and "Push notifications" in titles


def test_every_curated_suggestion_has_a_reason_and_its_own_source(researcher):
    for entry in researcher.entries:
        for topic in entry.topics:
            assert topic.id.startswith(f"{entry.id}/")
            assert topic.why.endswith(".") and len(topic.why) <= 200
            assert str(topic.source.url).startswith("https://")


def start(client, request=SHOP):
    sid = client.post("/sessions", json={"original_request": request}).json()[
        "session"
    ]["id"]
    root = f"/sessions/{sid}"
    client.post(f"{root}/analyse")
    client.post(f"{root}/questions/generate")
    research = client.post(f"{root}/research").json()
    return root, {t["title"]: t for t in research["topics"]}


def choose(client, root, topic, action):
    return client.post(
        f"{root}/research/suggestions/{topic['id']}", json={"action": action}
    )


def labels(client, root):
    state = client.post(f"{root}/questions/generate").json()
    by_id = {item["id"]: item["label"] for item in state["items"]}
    return [by_id[q["item_id"]] for q in state["questions"]]


def test_shop_suggestions_wait_for_the_team(tmp_path):
    settings = Settings(database_path=tmp_path / "s.db", research_enabled=True)
    with TestClient(create_app(settings)) as client:
        root, topics = start(client)
        returns = topics["Returns and refunds"]
        assert returns["matched"] == "online store"
        assert returns["source"]["publisher"] == "GOV.UK"
        assert topics["Tax invoices"]["source"]["url"] == "https://www.gst.gov.in/"
        # The analysis already asks about payment, so it is not suggested.
        assert "Payment methods" not in topics
        before = labels(client, root)
        assert "Returns and refunds" not in before

        # Ask this: one open decision and its question, straight away.
        result = choose(client, root, returns, "ask").json()
        assert {t["title"]: t["status"] for t in result["topics"]}[
            "Returns and refunds"
        ] == "asked"
        assert labels(client, root) == [*before, "Returns and refunds"]
        assert choose(client, root, returns, "ask").status_code == 409

        # Not needed: nothing added; undo asks it after all.
        invoices = topics["Tax invoices"]
        result = choose(client, root, invoices, "dismiss").json()
        assert {t["title"]: t["status"] for t in result["topics"]}[
            "Tax invoices"
        ] == "dismissed"
        assert "Tax invoices" not in labels(client, root)
        assert choose(client, root, invoices, "dismiss").status_code == 200

        # Re-running research keeps the choices.
        again = client.post(f"{root}/research").json()
        assert {t["title"]: t["status"] for t in again["topics"]}["Tax invoices"] == (
            "dismissed"
        )
        assert client.get(f"{root}/workspace").json()["research"] == again

        # The client sees only what the team asked.
        token = client.post(f"{root}/share").json()["token"]
        client_view = str(client.get(f"/answer/{token}").json())
        assert "refunds" in client_view and "GST" not in client_view

        # The export records what was considered and not asked.
        client.post(f"{root}/brief/refine")
        export = client.get(f"{root}/brief/export?format=markdown").text
        assert "## Research suggestions not asked" in export
        assert "- Tax invoices — A GST-registered business" in export

        choose(client, root, invoices, "ask")
        assert "Tax invoices" in labels(client, root)
        history = [
            entry["description"] for entry in client.get(f"{root}/activity").json()
        ]
        assert "Research suggestion marked not needed: Tax invoices" in history
        assert "Research suggestion asked: Returns and refunds" in history


def test_unknown_suggestions_are_refused(tmp_path):
    settings = Settings(database_path=tmp_path / "u.db", research_enabled=True)
    with TestClient(create_app(settings)) as client:
        root, _ = start(client)
        missing = client.post(
            f"{root}/research/suggestions/e-commerce/nothing", json={"action": "ask"}
        )
        assert missing.status_code == 409
        bad = client.post(
            f"{root}/research/suggestions/e-commerce/tax-invoices",
            json={"action": "approve"},
        )
        assert bad.status_code == 422
