from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas.domain import AuditEvent, SourceDocument
from app.services.storage import Storage


def test_workspace_restores_saved_decisions_and_protects_source_boundaries(tmp_path):
    db = tmp_path / "workspace.sqlite3"
    client = TestClient(create_app(Settings(database_path=db, research_enabled=True)))
    storage = Storage(db)
    with client:

        def capture():
            created = client.post(
                "/sessions",
                json={"original_request": "Build a modern website quickly."},
            )
            assert created.status_code == 201
            return created.json()["session"]["id"]

        sid, other = capture(), capture()
        root = f"/sessions/{sid}"

        def post(path, payload=None):
            response = client.post(root + path, json=payload)
            assert 200 <= response.status_code < 300, response.text
            return response.json()

        empty = client.get(root + "/workspace").json()
        assert empty["analysis"] is None and empty["questions"] is None
        post("/analyse")
        post("/research")
        questions = post("/questions/generate")["questions"]
        qid = questions[0]["id"]
        answer = post(
            f"/questions/{qid}/respond",
            {"action": "accept", "text": "🌍 Home and About."},
        )["answer"]
        brief = post("/brief/refine")
        brief = post("/brief/approve", {"revision": brief["revision"]})
        plan = post("/plan/propose")
        milestone = plan["milestones"][0]
        plan = post(
            f"/plan/milestones/{milestone['id']}",
            {"action": "approve", "revision": milestone["updated_at"]},
        )
        activity_count = len(storage.list(AuditEvent, sid))

        snapshot = client.get(root + "/workspace")
        assert snapshot.headers["X-BriefReady-Research"] == "enabled"
        data = snapshot.json()
        assert data["brief"] == brief and data["plan"] == plan
        assert data["research"]["domain"] == "Web development"
        assert qid not in {row["id"] for row in data["questions"]}
        pages = next(
            item for item in data["analysis"]["items"] if item["label"] == "Pages"
        )
        source_id = answer["source_document_id"]
        assert pages["source_document_id"] == source_id
        source = client.get(f"{root}/sources/{source_id}").json()
        assert source["text"][pages["start"] : pages["end"]] == pages["quotation"]
        assert client.get(f"/sessions/{other}/sources/{source_id}").status_code == 404
        research = next(
            row
            for row in storage.list(SourceDocument, sid)
            if row.source_type == "research"
        )
        assert client.get(f"{root}/sources/{research.id}").status_code == 404
        feed = client.get(root + "/activity").json()
        assert feed[0]["description"] == "Milestone approved"
        assert all(set(row) == {"id", "timestamp", "description"} for row in feed)
        assert len(storage.list(AuditEvent, sid)) == activity_count
        assert client.delete(root).status_code == 204
        assert client.get(root + "/workspace").status_code == 404
