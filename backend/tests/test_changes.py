"""Reviewing scope changes after a brief and plan were approved."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas.domain import AuditEvent
from app.services.storage import Storage


def setup(client):
    sid = client.post(
        "/sessions", json={"original_request": "Build a modern website quickly."}
    ).json()["session"]["id"]
    base = f"/sessions/{sid}"
    client.post(f"{base}/analyse")
    state = client.post(f"{base}/questions/generate").json()
    labels = {item["id"]: item["label"] for item in state["items"]}
    questions = {labels[q["item_id"]]: q for q in state["questions"]}
    for label, text in (
        ("Deadline", "Live by 14 March 2099."),
        ("Pages", "Home and Contact."),
    ):
        saved = client.post(
            f"{base}/questions/{questions[label]['id']}/respond",
            json={"action": "accept", "text": text},
        )
        assert saved.status_code == 200, saved.text
    return sid, base, questions


def approve(client, base):
    brief = client.post(f"{base}/brief/refine").json()
    result = client.post(f"{base}/approve", json={"revision": brief["revision"]})
    assert result.status_code == 200, result.text
    return result.json()["plan"]


def test_a_changed_answer_is_reviewed_and_only_affected_scope_is_reapproved(
    tmp_path,
):
    settings = Settings(database_path=tmp_path / "c.db")
    with TestClient(create_app(settings)) as client:
        sid, base, questions = setup(client)
        first = approve(client, base)
        # Nothing has changed since the only approval.
        assert client.get(f"{base}/changes").json()["changes"] == []

        pages = questions["Pages"]
        changed = client.post(
            f"{base}/questions/{pages['id']}/respond",
            json={"action": "edit", "text": "Home, About and Contact."},
        )
        assert changed.status_code == 200, changed.text
        assert client.get(f"{base}/workspace").json()["brief"]["status"] == (
            "DRAFT - not approved"
        )

        report = client.get(f"{base}/changes").json()
        assert report["approved_at"]
        [change] = report["changes"]
        assert change["label"] == "Pages" and change["kind"] == "corrected"
        assert change["previous"] == "Home and Contact."
        assert change["current"] == "Home, About and Contact."
        affected = {(c["kind"], c["text"]) for c in change["affected"]}
        old_step = next(
            m for m in first["milestones"] if m["scope_item_id"] == pages["item_id"]
        )
        assert ("step", old_step["title"]) in affected
        assert any(kind == "check" for kind, _ in affected)

        # Re-approval: unaffected commitments keep their approval.
        second = approve(client, base)
        events = Storage(settings.resolved_database_path).list(AuditEvent, sid)
        carried = {e.entity_id for e in events if e.action == "approval_carried_over"}
        for entry in second["milestones"] + second["criteria"]:
            assert entry["approval_status"] == "approved"
            if entry["scope_item_id"] == pages["item_id"]:
                assert entry["id"] not in carried
            else:
                assert entry["id"] in carried
        history = [e["description"] for e in client.get(f"{base}/activity").json()]
        assert "Commitment carried over unchanged" in history
        assert "Scope changed after approval" in history

        # The revised plan, exported and in the proposal, records the change.
        exported = client.get(f"{base}/brief/export?format=markdown").text
        assert "## Changes since last approval" in exported
        assert "“Home and Contact.” → “Home, About and Contact.”" in exported
        assert "Affects step:" in exported
        proposal = client.get(f"{base}/proposal").json()
        assert [c["label"] for c in proposal["changes"]] == ["Pages"]


def test_a_new_answer_after_approval_is_new_scope(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "n.db"))) as client:
        _, base, questions = setup(client)
        approve(client, base)
        style = questions["Visual style"]
        answered = client.post(
            f"{base}/questions/{style['id']}/respond",
            json={"action": "accept", "text": "Navy and white, clean layout."},
        )
        assert answered.status_code == 200, answered.text
        [change] = client.get(f"{base}/changes").json()["changes"]
        assert change["kind"] == "answered"
        assert change["current"] == "Navy and white, clean layout."
        assert change["item_id"] == style["item_id"]
        assert change["label"] == "Visual style"
        # It was a still-open question, so the earlier wording is the request's.
        assert change["previous"] == "modern"


def test_no_report_before_any_approval(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "e.db"))) as client:
        _, base, _ = setup(client)
        assert client.get(f"{base}/changes").json() == {
            "approved_at": None,
            "changes": [],
        }
        assert client.get("/sessions/missing/changes").status_code == 404
