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
