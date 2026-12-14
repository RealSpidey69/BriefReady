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
        assert milestone["title"] == "Create the website"
        assert milestone["phase"] == "Build" and milestone["owner"] == "team"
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
        assert "Target date, in the client's words: “30 June 2027”" in exported
        assert criterion["text"] in final_checks and date["text"] not in final_checks

        milestone = result["milestones"][0]
        edited = decide("milestones", milestone, "edit", wording="review")
        assert edited.status_code == 200
        edited_milestone = edited.json()["milestones"][0]
        assert edited_milestone["approval_status"] == "proposed"
        assert edited_milestone["title"] == "Demonstrate the website to the client"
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


BAKERY = (
    "Hi, I run a small bakery in Pune. I need an online store where customers "
    "can order cakes, pay with UPI, and pick a delivery slot. Should work on "
    "phones. Budget is 40000 INR and we want it before Diwali."
)


def test_plan_reads_as_phased_steps_with_client_tasks_and_checks(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "bake.db"))) as client:
        sid = client.post("/sessions", json={"original_request": BAKERY}).json()[
            "session"
        ]["id"]
        root = f"/sessions/{sid}"
        client.post(f"{root}/analyse")
        questions = client.post(f"{root}/questions/generate").json()
        labels = {item["id"]: item["label"] for item in questions["items"]}
        content = next(
            q for q in questions["questions"] if labels[q["item_id"]] == "Content owner"
        )
        answered = client.post(
            f"{root}/questions/{content['id']}/respond",
            json={"action": "accept", "text": "I will send the cake photos."},
        )
        assert answered.status_code == 200
        brief = client.post(f"{root}/brief/refine").json()
        approved = client.post(
            f"{root}/brief/approve", json={"revision": brief["revision"]}
        )
        assert approved.status_code == 200, approved.text
        plan = client.post(f"{root}/plan/propose").json()
        steps = [(m["phase"], m["title"], m["owner"]) for m in plan["milestones"]]
        # The client's own task comes first and is marked as theirs.
        assert steps[0] == (
            "Client inputs",
            "Receive the content from the client",
            "client",
        )
        assert ("Build", "Create the online store", "team") in steps
        assert ("Build", "Add payment method", "team") in steps
        # Budget is a check on the whole project, not a work step.
        assert not any("budget" in title.casefold() for _, title, _ in steps)
        budget = [c for c in plan["criteria"] if "budget" in c["text"].casefold()]
        assert budget == [] or budget[0]["milestone_id"] is None
        assert {m["expected_output"] for m in plan["milestones"]} <= {
            *BAKERY.split(),
            "online store",
            "order cakes",
            "pay with UPI",
            "pick a delivery slot",
            "work on phones",
            "I will send the cake photos.",
        }

        for entry in plan["milestones"]:
            plan = client.post(
                f"{root}/plan/milestones/{entry['id']}",
                json={"action": "approve", "revision": entry["updated_at"]},
            ).json()
        exported = client.get(f"{root}/brief/export?format=markdown").text
        assert "decisions confirmed" in exported
        assert "## Missing decisions" in exported
        assert "## Questions for the client" in exported
        assert "### Client inputs" in exported and "### Build" in exported
        assert "1. Receive the content from the client (client)" in exported
        assert "“pay with UPI”" in exported
        assert exported.index("### Client inputs") < exported.index("### Build")


def test_reworded_brief_fields_are_planned_and_custom_wording_is_checked(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "word.db"))) as client:
        sid = client.post(
            "/sessions", json={"original_request": "Build a modern website quickly."}
        ).json()["session"]["id"]
        root = f"/sessions/{sid}"
        client.post(f"{root}/analyse")
        brief = client.post(f"{root}/brief/refine").json()
        website = next(f for f in brief["fields"] if f["label"] == "Website")
        # Approval refuses a rewording that adds a date the client never gave,
        # which is what lets the plan trust approved wording.
        dated = client.patch(
            f"{root}/brief",
            json={
                "revision": brief["revision"],
                "values": {website["item_id"]: "Build a website by 1 July 2027"},
            },
        ).json()
        blocked = client.post(
            f"{root}/brief/approve", json={"revision": dated["revision"]}
        )
        assert blocked.status_code == 409
        brief = dated
        saved = client.patch(
            f"{root}/brief",
            json={
                "revision": brief["revision"],
                "values": {website["item_id"]: "Build a website"},
            },
        ).json()
        approved = client.post(
            f"{root}/brief/approve", json={"revision": saved["revision"]}
        )
        assert approved.status_code == 200, approved.text

        # A validated rewording is planned, and the client's words are kept.
        plan = client.post(f"{root}/plan/propose").json()
        assert len(plan["milestones"]) == 1
        step = plan["milestones"][0]
        assert step["expected_output"] == "Build a website"
        assert step["client_quote"] == "website"

        def edit(row, kind="milestones", **body):
            return client.post(
                f"{root}/plan/{kind}/{row['id']}",
                json={"revision": row["updated_at"], **body},
            )

        # Custom wording may not add dates, numbers or durations.
        refused = edit(step, action="edit", custom="Launch the website by 1 July")
        assert refused.status_code == 409
        assert "1" in refused.json()["detail"]
        assert edit(step, action="edit", custom="  ").status_code == 422
        both = edit(step, action="edit", wording="review", custom="Ship it")
        assert both.status_code == 422

        custom = edit(step, action="edit", custom="Design and build the website")
        assert custom.status_code == 200, custom.text
        step = custom.json()["milestones"][0]
        assert step["title"] == "Design and build the website"
        assert step["approval_status"] == "proposed"
        approved_step = edit(step, action="approve").json()["milestones"][0]
        assert approved_step["title"] == "Design and build the website"
        assert approved_step["approval_status"] == "approved"

        export = client.get(f"{root}/brief/export").text
        assert (
            "1. Design and build the website — agreed: Build a website "
            "(client said: “website”)"
        ) in export


def test_supplier_style_labels_name_the_thing_supplied():
    from app.services.plan import _milestone

    for label in ("Content owner", "Content provider", "Content provision"):
        step = _milestone("inputs", label, "I will send the photos.", "default")
        assert step["title"] == "Receive the content from the client"
        assert step["owner"] == "client"


def test_step_titles_lower_case_words_but_keep_acronyms():
    from app.services.plan import _milestone

    assert (
        _milestone("feature", "UPI Payment", "pay with UPI", "default")["title"]
        == "Add UPI payment"
    )
    assert (
        _milestone("deliverable", "Online Store", "online store", "default")["title"]
        == "Create the online store"
    )


def test_preview_and_one_click_approval(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "one.db"))) as client:
        sid = client.post("/sessions", json={"original_request": BAKERY}).json()[
            "session"
        ]["id"]
        root = f"/sessions/{sid}"
        client.post(f"{root}/analyse")
        brief = client.post(f"{root}/brief/refine").json()
        # The preview shows the steps without saving anything.
        preview = client.get(f"{root}/plan/preview").json()
        titles = [step["title"] for step in preview]
        assert "Create the online store" in titles
        assert client.post(f"{root}/plan/propose").status_code == 409
        result = client.post(f"{root}/approve", json={"revision": brief["revision"]})
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["brief"]["status"] == "APPROVED"
        plan = body["plan"]
        assert [m["title"] for m in plan["milestones"]] == titles
        statuses = {e["approval_status"] for e in plan["milestones"] + plan["criteria"]}
        assert statuses == {"approved"}
        assert len(plan["approved_definition_of_done"]) == len(plan["criteria"])
        # A stale revision is refused with a plain conflict.
        again = client.post(f"{root}/approve", json={"revision": brief["revision"]})
        assert again.status_code == 409
