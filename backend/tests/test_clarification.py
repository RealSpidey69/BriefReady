from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas.domain import Answer, AuditEvent, Question, SourceDocument
from app.services.storage import Storage

GOLDEN = "Build a modern website quickly."


def test_golden_clarification_loop(tmp_path):
    db_path = tmp_path / "clarification.sqlite3"
    storage = Storage(db_path)
    with TestClient(create_app(Settings(database_path=db_path))) as client:
        session_id = client.post("/sessions", json={"original_request": GOLDEN}).json()[
            "session"
        ]["id"]
        base = f"/sessions/{session_id}"
        initial = client.post(f"{base}/analyse").json()

        def generate():
            response = client.post(f"{base}/questions/generate")
            assert response.status_code == 200
            return response.json()

        def draft():
            response = client.get(f"{base}/brief/draft")
            assert response.status_code == 200
            assert response.json()["status"] == "DRAFT - not approved"
            return {
                field["label"]: field["value"] for field in response.json()["fields"]
            }

        assert draft()["Pages"] == "To be confirmed"
        state = generate()
        assert state == generate()
        assert [q["text"] for q in state["questions"][:3]] == [
            "Which pages do you need on day one?",
            "What date do you need it live by?",
            "Who will supply the text and images?",
        ]
        assert len(state["questions"]) == 5
        pages, deadline, owner, done, style = [q["id"] for q in state["questions"]]

        def respond(question, action, text=""):
            response = client.post(
                f"{base}/questions/{question}/respond",
                json={"action": action, "text": text},
            )
            assert response.status_code == 200, response.text
            return response.json()

        def item(result, label):
            return next(entry for entry in result["items"] if entry["label"] == label)

        vague = respond(deadline, "accept", "ASAP")
        assert item(vague, "Deadline")["classification"] == "Unclear"
        deadline_question = next(q for q in vague["questions"] if q["id"] == deadline)
        assert deadline_question["text"].startswith("You said “ASAP”.")
        assert respond(deadline, "accept", "ASAP")["answer"] == vague["answer"]
        deferred = respond(deadline, "defer")
        assert deferred["questions"][-1]["status"] == "deferred"
        assert deferred["questions"][-1]["id"] == deadline
        assert draft()["Deadline"] == "To be confirmed"

        exact = "  Home, About and Café Menu.\n"
        accepted = respond(pages, "accept", exact)
        page_item = item(accepted, "Pages")
        assert page_item["classification"] == "Confirmed"
        # The quote is the answering sentence, with exact offsets into the
        # verbatim answer; surrounding whitespace is not part of it.
        assert page_item["quotation"] == exact.strip()
        assert page_item["start"] == 2 and page_item["end"] == 2 + len(exact.strip())
        assert (
            page_item["source_document_id"] == accepted["answer"]["source_document_id"]
        )
        assert page_item["approval_status"] == "proposed"
        assert accepted["evidence"]["q"] == 1
        assert accepted["evidence"]["h"] == 0
        assert accepted["evidence"]["entailment"]["label"] == "entailment"
        assert accepted["evidence"]["status"] == "needs_review"
        assert pages not in {q["id"] for q in accepted["questions"]}
        assert respond(pages, "accept", exact)["answer"] == accepted["answer"]
        assert draft()["Pages"] == exact.strip()

        edited = respond(deadline, "edit", "Launch by 30 June 2027.")
        assert item(edited, "Deadline")["classification"] == "Confirmed"
        assert deadline not in {q["id"] for q in edited["questions"]}

        rejected = respond(owner, "reject", "The client hasn’t assigned anyone.")
        assert item(rejected, "Content owner")["classification"] == "Missing"
        assert rejected["evidence"]["q"] == 0
        assert [q["id"] for q in generate()["questions"]] == [done, style]
        assert draft()["Content owner"] == "To be confirmed"
        assert draft()["Definition of done"] == "To be confirmed"
        assert client.post(f"{base}/analyse").json() == initial
        assert client.post(f"{base}/validate").json()["eligible_item_ids"] == []
        assert client.get(base).json()["original_request"]["text"] == GOLDEN

        assert len(storage.list(Answer, session_id)) == 5
        assert len(storage.list(SourceDocument, session_id)) == 5
        assert storage.get(Question, pages).status == "resolved"
        assert storage.get(Question, owner).status == "rejected"
        _, evidence, _, _ = storage.evidence_snapshot(session_id)
        assert {s.document.text for s in evidence if s.verified} == {
            GOLDEN,
            exact,
            "Launch by 30 June 2027.",
        }
        events = storage.list(AuditEvent, session_id)
        assert {e.action for e in events if e.entity_type == "Question"} == {
            "question_accept",
            "question_defer",
            "question_edit",
            "question_reject",
        }
        assert sum(e.entity_type == "Question" for e in events) == 5


def test_question_request_boundaries(tmp_path):
    with TestClient(
        create_app(Settings(database_path=tmp_path / "clarification.sqlite3"))
    ) as client:

        def create():
            return client.post("/sessions", json={"original_request": GOLDEN}).json()[
                "session"
            ]["id"]

        sid, other = create(), create()
        path = f"/sessions/{sid}"
        assert client.post(f"{path}/questions/generate").json()["questions"] == []
        assert client.get(f"{path}/brief/draft").json()["fields"] == []
        client.post(f"{path}/analyse")
        question = client.post(f"{path}/questions/generate").json()["questions"][0]
        url = f"/questions/{question['id']}/respond"
        accept = {"action": "accept", "text": "Home and About."}
        assert client.post(f"/sessions/{other}{url}", json=accept).status_code == 404
        assert (
            client.post(
                f"{path}{url}", json={"action": "edit", "text": " "}
            ).status_code
            == 422
        )
        assert (
            client.post(f"{path}{url}", json={**accept, "text": "x" * 2001}).status_code
            == 422
        )
        assert client.post(f"{path}{url}", json=accept).status_code == 200
        assert client.post(f"{path}{url}", json={"action": "reject"}).status_code == 409
