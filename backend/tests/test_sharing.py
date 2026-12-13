"""Private client answer links and reviewing what the client sends."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

GOLDEN = "Build a modern website quickly."


def workspace(client):
    sid = client.post("/sessions", json={"original_request": GOLDEN}).json()["session"][
        "id"
    ]
    base = f"/sessions/{sid}"
    client.post(f"{base}/analyse")
    state = client.post(f"{base}/questions/generate").json()
    labels = {item["id"]: item["label"] for item in state["items"]}
    questions = {labels[q["item_id"]]: q["id"] for q in state["questions"]}
    return sid, base, questions


def test_link_shows_only_the_request_and_open_questions(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "s.db"))) as client:
        sid, base, questions = workspace(client)
        assert client.get(f"{base}/share").json() == {"token": None}
        token = client.post(f"{base}/share").json()["token"]
        assert token and token != sid
        assert client.get(f"{base}/share").json() == {"token": token}

        view = client.get(f"/answer/{token}")
        assert view.status_code == 200
        body = view.json()
        assert body["request"] == GOLDEN
        assert {q["id"] for q in body["questions"]} == set(questions.values())
        # Nothing from the workspace beyond the request and questions.
        assert set(body) == {"request", "questions"}
        assert sid not in view.text

        # A new link turns the old one off; turning off removes it.
        newer = client.post(f"{base}/share").json()["token"]
        assert client.get(f"/answer/{token}").status_code == 404
        assert client.get(f"/answer/{newer}").status_code == 200
        assert client.delete(f"{base}/share").json() == {"token": None}
        assert client.get(f"/answer/{newer}").status_code == 404
        assert client.get("/answer/not-a-real-token").status_code == 404


def test_client_answers_wait_for_review_before_they_count(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "s.db"))) as client:
        _, base, questions = workspace(client)
        token = client.post(f"{base}/share").json()["token"]
        pages, deadline = questions["Pages"], questions["Deadline"]

        empty = client.post(
            f"/answer/{token}", json={"answers": [{"question_id": pages, "text": " "}]}
        )
        assert empty.status_code == 409
        sent = client.post(
            f"/answer/{token}",
            json={
                "answers": [
                    {"question_id": pages, "text": "Home, About and Contact."},
                    {"question_id": deadline, "text": "Live by 30 June 2027."},
                ]
            },
        )
        assert sent.json() == {"received": 2}

        # Not evidence yet: items stay open and nothing is eligible.
        state = client.post(f"{base}/questions/generate").json()
        labels = {item["label"]: item for item in state["items"]}
        assert labels["Pages"]["classification"] == "Missing"
        waiting = {s["question_id"]: s for s in state["submissions"]}
        # The read-only question view and a reload both show waiting answers.
        assert (
            client.get(f"{base}/questions").json()["submissions"]
            == state["submissions"]
        )
        restored = client.get(f"{base}/workspace").json()
        assert restored["submissions"] == state["submissions"]
        assert waiting[pages]["text"] == "Home, About and Contact."
        validation = client.post(f"{base}/validate").json()
        assert all(
            waiting[pages]["source_id"] not in row["checked_source_ids"]
            for row in validation["results"]
        )

        # Using an answer runs the normal answer flow and confirms the item.
        used = client.post(
            f"{base}/questions/{pages}/respond",
            json={"action": "accept", "text": waiting[pages]["text"]},
        ).json()
        assert {i["label"]: i for i in used["items"]}["Pages"][
            "classification"
        ] == "Confirmed"
        assert pages not in {s["question_id"] for s in used["submissions"]}
        # Other questions' waiting answers stay visible after using one.
        assert deadline in {s["question_id"] for s in used["submissions"]}

        # Ignoring an answer hides it and leaves the question open.
        ignored = client.post(
            f"{base}/questions/{deadline}/submissions/"
            f"{waiting[deadline]['source_id']}/dismiss"
        ).json()
        assert ignored["submissions"] == []
        assert deadline in {q["id"] for q in ignored["questions"]}

        # Answered questions can't be answered again through the link.
        again = client.post(
            f"/answer/{token}",
            json={"answers": [{"question_id": pages, "text": "Only Home."}]},
        )
        assert again.status_code == 409
        history = [e["description"] for e in client.get(f"{base}/activity").json()]
        assert "Client sent an answer" in history
        assert "Client answer ignored" in history


def test_links_and_answers_stay_inside_their_session(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "s.db"))) as client:
        _, base_a, questions_a = workspace(client)
        _, base_b, _ = workspace(client)
        token_b = client.post(f"{base_b}/share").json()["token"]
        foreign = client.post(
            f"/answer/{token_b}",
            json={"answers": [{"question_id": questions_a["Pages"], "text": "Home."}]},
        )
        assert foreign.status_code == 409
        assert client.post("/sessions/missing/share").status_code == 404
