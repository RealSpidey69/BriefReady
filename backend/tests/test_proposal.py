"""The initial-versus-final prompt comparison and printable proposal."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

BAKERY = (
    "Hi, I run a small bakery in Pune. I need an online store where customers "
    "can order cakes, pay with UPI, and pick a delivery slot. Should work on "
    "phones. Budget is around 40k and we want it before Diwali."
)


def start(client, text=BAKERY):
    sid = client.post("/sessions", json={"original_request": text}).json()["session"][
        "id"
    ]
    base = f"/sessions/{sid}"
    client.post(f"{base}/analyse")
    return base


def test_proposal_needs_a_brief_and_a_session(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "p.db"))) as client:
        assert client.get("/sessions/missing/proposal").status_code == 404
        base = start(client)
        missing = client.get(f"{base}/proposal")
        assert missing.status_code == 404
        assert "Build the brief first" in missing.json()["detail"]


def test_draft_proposal_compares_initial_and_final_prompt(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "p.db"))) as client:
        base = start(client)
        client.post(f"{base}/brief/refine")
        view = client.get(f"{base}/proposal").json()
        assert view["status"] == "DRAFT - not approved"
        assert view["title"] == "Project proposal: online store"
        assert view["original_request"] == BAKERY
        # Vague phrases come from the initial analysis, with exact offsets.
        spans = {s["text"]: s for s in view["vague_spans"]}
        assert {"Budget is around 40k", "before Diwali"} <= set(spans)
        for span in view["vague_spans"]:
            assert BAKERY[span["start"] : span["end"]] == span["text"]
            assert span["resolved"] is False
        assert all(r["source"] == "request" for r in view["requirements"])
        assert {"Online store", "Payment method"} <= {
            r["label"] for r in view["requirements"]
        }
        open_labels = {d["label"] for d in view["open_decisions"]}
        assert {"Budget", "Deadline", "Pages"} <= open_labels
        prompt = view["final_prompt"]
        assert prompt.startswith("Plan and deliver the online store for a client.")
        assert "Draft: the client has not approved this brief yet." in prompt
        for requirement in view["requirements"]:
            assert f"- {requirement['label']}: {requirement['value']}" in prompt
        assert view["plan"] == []
        counts = view["counts"]
        assert counts["words_before"] == len(BAKERY.split())
        assert counts["words_after"] == len(prompt.split())
        assert counts["vague_found"] == len(view["vague_spans"])
        assert counts["confirmed"] == len(view["requirements"])


def test_answers_resolve_vague_phrases_and_approved_plan_is_included(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "p.db"))) as client:
        base = start(client)
        state = client.post(f"{base}/questions/generate").json()
        labels = {item["id"]: item["label"] for item in state["items"]}
        asked = {labels[q["item_id"]]: q for q in state["questions"]}
        for label, text in [
            ("Deadline", "Live by 20 October 2027."),
            ("Content owner", "I will send the cake photos."),
        ]:
            answered = client.post(
                f"{base}/questions/{asked[label]['id']}/respond",
                json={"action": "accept", "text": text},
            )
            assert answered.status_code == 200
        brief = client.post(f"{base}/brief/refine").json()
        approved = client.post(
            f"{base}/brief/approve", json={"revision": brief["revision"]}
        )
        assert approved.status_code == 200, approved.text
        plan = client.post(f"{base}/plan/propose").json()
        first, *others = plan["milestones"]
        client.post(
            f"{base}/plan/milestones/{first['id']}",
            json={"action": "approve", "revision": first["updated_at"]},
        )

        view = client.get(f"{base}/proposal").json()
        assert view["status"] == "APPROVED"
        deadline = next(s for s in view["vague_spans"] if s["label"] == "Deadline")
        assert deadline["resolved"] is True
        assert view["counts"]["vague_resolved"] >= 1
        sources = {r["label"]: r["source"] for r in view["requirements"]}
        assert sources["Deadline"] == "answer"
        assert sources["Online store"] == "request"
        # Only approved plan steps appear, numbered from 1.
        steps = [step for phase in view["plan"] for step in phase["steps"]]
        assert [step["number"] for step in steps] == [1]
        assert steps[0]["title"] == first["title"]
        assert steps[0]["owner"] == first["owner"]
        prompt = view["final_prompt"]
        assert "Draft:" not in prompt
        assert "Plan:\n1. " in prompt
        assert "Live by 20 October 2027." in prompt
        # Open decisions carry the question to send the client.
        budget = next(d for d in view["open_decisions"] if d["label"] == "Budget")
        assert budget["question"] and budget["question"].endswith("?")
        assert f"- Budget — ask: {budget['question']}" in prompt
