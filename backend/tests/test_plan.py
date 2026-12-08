from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_plan_exports_only_current_approved_scope(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "plan.db"))) as client:
        sid = client.post(
            "/sessions", json={"original_request": "Build a modern website quickly."}
        ).json()["session"]["id"]
        root = f"/sessions/{sid}"
        url = f"{root}/plan"
        client.post(f"{root}/analyse")
        questions = client.post(f"{root}/questions/generate").json()["questions"]
        deadline = questions[1]["id"]
        assert (
            client.post(
                f"{root}/questions/{deadline}/respond",
                json={"action": "accept", "text": "30 June 2027"},
            ).status_code
            == 200
        )

        def refine():
            return client.post(f"{root}/brief/refine").json()

        def approve(brief):
            response = client.post(
                f"{root}/brief/approve", json={"revision": brief["revision"]}
            )
            assert response.status_code == 200, response.text
            return response.json()

        def propose():
            response = client.post(f"{url}/propose")
            assert response.status_code == 200, response.text
            return response.json()

        def decide(kind, row, action, **extra):
            return client.post(
                f"{url}/{kind}/{row['id']}",
                json={"action": action, "revision": row["updated_at"], **extra},
            )

        def done():
            exported = client.get(f"{root}/brief/export?format=markdown").text
            return exported, exported.split("## Definition of done\n")[1].strip()

        assert client.post(f"{url}/propose").status_code == 409
        brief = approve(refine())
        state = propose()
        assert state == propose()
        assert len(state["milestones"]) == 1
        assert len(state["definition_of_done"]) == 2
        assert state["approved_definition_of_done"] == []
        milestone = state["milestones"][0]
        criterion = next(row for row in state["criteria"] if row["milestone_id"])
        date = next(row for row in state["criteria"] if not row["milestone_id"])
        assert "30 June 2027" in date["text"]
        assert milestone["expected_output"] == "website"
        assert "Page list" not in str(state)
        assert "## Milestones" not in done()[0]
        assert done()[1] == "To be confirmed"

        # Editable templates have no free-text lane for manufactured dates.
        invented = decide("criteria", date, "edit", wording="Ship 1 July 2027")
        assert invented.status_code == 422
        assert (
            decide(
                "milestones",
                milestone,
                "edit",
                wording="review",
                expected_output="Ship 1 July 2027",
            ).status_code
            == 422
        )
        assert "1 July 2027" not in client.get(f"{root}/brief/export").text

        approved_check = decide("criteria", criterion, "approve").json()
        assert approved_check["approved_definition_of_done"] == []
        assert done()[1] == "To be confirmed"
        result = decide("milestones", milestone, "approve").json()
        assert len(result["approved_definition_of_done"]) == 1
        exported, final_checks = done()
        assert "## Milestones" in exported
        assert criterion["text"] in final_checks and date["text"] not in final_checks

        milestone = result["milestones"][0]
        edited = decide("milestones", milestone, "edit", wording="review")
        assert edited.status_code == 200
        edited_milestone = edited.json()["milestones"][0]
        assert edited_milestone["approval_status"] == "proposed"
        assert edited_milestone["title"] == "Review confirmed scope"
        assert "## Milestones" not in done()[0] and done()[1] == "To be confirmed"
        assert decide("milestones", milestone, "approve").status_code == 409
        assert decide("criteria", date, "reject").status_code == 200
        assert decide("milestones", edited_milestone, "approve").status_code == 200

        # Editing and reapproving the brief makes the prior plan revision stale.
        website = next(
            field for field in brief["fields"] if field["label"] == "Website"
        )
        save = client.patch(
            f"{root}/brief",
            json={
                "revision": brief["revision"],
                "values": {website["item_id"]: "Website"},
            },
        )
        assert save.status_code == 200
        assert "## Milestones" not in done()[0]
        approve(save.json())
        assert decide("criteria", date, "approve").status_code == 409
        assert propose()["approved_definition_of_done"] == []
        assert "## Milestones" not in done()[0]
        assert client.delete(root).status_code == 204
