from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_refine_edit_export_and_approve(tmp_path):
    with TestClient(
        create_app(Settings(database_path=tmp_path / "brief.sqlite3"))
    ) as client:
        request = {"original_request": "Build a modern website quickly."}
        sid = client.post("/sessions", json=request).json()["session"]["id"]
        root = f"/sessions/{sid}"
        client.post(f"{root}/analyse")
        questions = client.post(f"{root}/questions/generate").json()["questions"]
        brief_url = f"{root}/brief"

        def refine():
            response = client.post(f"{brief_url}/refine")
            assert response.status_code == 200
            return response.json()

        def edit(brief, field, value):
            return client.patch(
                brief_url,
                json={"revision": brief["revision"], "values": {field: value}},
            )

        def approve(brief):
            return client.post(
                f"{brief_url}/approve", json={"revision": brief["revision"]}
            )

        initial = refine()
        assert initial == refine()
        assert initial["status"] == "DRAFT - not approved"
        website, pages = (
            next(field for field in initial["fields"] if field["label"] == label)
            for label in ("Website", "Pages")
        )
        assert website["value"] == "website"
        assert pages["value"] == "To be confirmed" and pages["quotation"] is None
        assert edit(initial, pages["item_id"], "Home").status_code == 409
        assert [row["label"] for row in initial["checklist"] if row["checked"]] == [
            "Website"
        ]
        plain = client.get(f"{root}/questions/export")
        assert "1. Which pages" in plain.text
        assert client.get(f"{root}/questions/export?format=markdown").text.startswith(
            "# Questions"
        )

        qid = questions[0]["id"]
        accepted = client.post(
            f"{root}/questions/{qid}/respond",
            json={"action": "accept", "text": "Home and About."},
        )
        assert accepted.status_code == 200
        assert "Which pages" not in client.get(f"{root}/questions/export").text
        updated = refine()
        assert any(
            row["checked"] and row["label"] == "Page list"
            for row in updated["checklist"]
        )
        assert edit(initial, website["item_id"], "Website").status_code == 409

        unsupported = edit(updated, pages["item_id"], "Home, About and Checkout.")
        assert unsupported.status_code == 200
        assert approve(unsupported.json()).status_code == 409
        assert client.post(f"{root}/validate").json()["eligible_item_ids"] == []
        saved = edit(unsupported.json(), pages["item_id"], "Home and About").json()
        assert saved == refine()
        approved = approve(saved)
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "APPROVED"
        assert approve(approved.json()).json() == approved.json()
        assert len(client.post(f"{root}/validate").json()["eligible_item_ids"]) == 2
        exported = client.get(f"{brief_url}/export?format=markdown")
        assert exported.text.startswith("# Project brief\nAPPROVED")
        assert "Pages: Home and About" in exported.text
        assert "Deadline: To be confirmed" in exported.text

        modified = edit(approved.json(), pages["item_id"], "Home and About.").json()
        assert modified["status"] == "DRAFT - not approved"
        assert client.get(f"{brief_url}/export").text.startswith(
            "Project brief\nDRAFT - not approved"
        )
        assert approve(approved.json()).status_code == 409
        assert approve(modified).status_code == 200
        deadline_id = questions[1]["id"]
        client.post(f"{root}/questions/{deadline_id}/respond", json={"action": "defer"})
        assert "DRAFT - not approved" in client.get(f"{brief_url}/export").text
        assert client.delete(root).status_code == 204
        assert client.get(f"{brief_url}/export").status_code == 404


def test_review_builds_complete_editable_handoff_for_second_request(tmp_path):
    original = "Build a mobile app. Users need to book appointments. Make it modern."
    with TestClient(
        create_app(Settings(database_path=tmp_path / "review.sqlite3"))
    ) as client:
        session = client.post("/sessions", json={"original_request": original}).json()
        root = f"/sessions/{session['session']['id']}"
        response = client.post(f"{root}/analyse/review")
        assert response.status_code == 200, response.text
        review = response.json()
        assert {item["classification"] for item in review["items"]} == {
            "Confirmed",
            "Unclear",
            "Missing",
        }
        assert all(
            item["quotation"] in original
            for item in review["items"]
            if item["classification"] == "Confirmed"
        )
        brief = review["brief"]
        assert brief["status"] == "DRAFT - not approved"
        assert brief["checklist"]
        field = next(
            field for field in brief["fields"] if field["label"] == "Mobile app"
        )
        saved = client.patch(
            f"{root}/brief",
            json={
                "revision": brief["revision"],
                "values": {field["item_id"]: "Appointment app"},
            },
        )
        assert saved.status_code == 200
        question = review["clarification"]["questions"][0]
        question_url = f"{root}/questions/{question['id']}"
        text = "Which appointment types should clients be able to book?"
        edited = client.patch(
            question_url,
            json={
                "text": text,
                "previous_text": question["text"],
            },
        )
        assert edited.status_code == 200
        assert (
            client.patch(
                question_url,
                json={
                    "text": "Concurrent stale edit?",
                    "previous_text": question["text"],
                },
            ).status_code
            == 409
        )
        rebuilt = client.post(f"{root}/analyse/review").json()
        assert rebuilt["brief"] == saved.json()
        assert text in {q["text"] for q in rebuilt["clarification"]["questions"]}
        for format in ("text", "markdown"):
            handoff = client.get(f"{root}/brief/export?format={format}").text
            for required in (
                original,
                "Confirmed requirements",
                "Unclear wording",
                "Missing decisions",
                "Deliverables checklist",
                "Questions for the client",
                "Appointment app",
                text,
            ):
                assert required in handoff
