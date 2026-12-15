"""Specific follow-ups, partial answers and mixed-language vague wording."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.clarification import assess


def session(client, request="Build a modern website quickly."):
    sid = client.post("/sessions", json={"original_request": request}).json()[
        "session"
    ]["id"]
    base = f"/sessions/{sid}"
    client.post(f"{base}/analyse")
    state = client.post(f"{base}/questions/generate").json()
    labels = {item["id"]: item["label"] for item in state["items"]}
    return base, {labels[q["item_id"]]: q for q in state["questions"]}


def respond(client, base, question, text, action="accept"):
    response = client.post(
        f"{base}/questions/{question['id']}/respond",
        json={"action": action, "text": text},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_kept_vague_answer_gets_a_specific_follow_up(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "f.db"))) as client:
        base, questions = session(client)
        deadline = questions["Deadline"]
        state = respond(client, base, deadline, "soon")
        asked = next(q for q in state["questions"] if q["id"] == deadline["id"])
        assert asked["text"] == "You said “soon”. What exact date should it be live by?"
        assert asked["asked"] == deadline["text"]
        # A second vague answer replaces the follow-up instead of stacking.
        state = respond(client, base, deadline, "in a few months")
        again = next(q for q in state["questions"] if q["id"] == deadline["id"])
        assert again["text"].count("You said") == 1
        assert again["asked"] == deadline["text"]
        # The client's answer page shows the follow-up wording.
        token = client.post(f"{base}/share").json()["token"]
        view = client.get(f"/answer/{token}").json()
        assert again["text"] in [q["text"] for q in view["questions"]]


def test_a_partial_answer_saves_the_sure_part_and_asks_about_the_rest(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "p.db"))) as client:
        base, questions = session(client)
        pages = questions["Pages"]
        result = respond(client, base, pages, "Home and About pages, maybe a blog.")
        assert result["follow_ups"] == ["maybe a blog"]
        item = next(i for i in result["items"] if i["id"] == pages["item_id"])
        assert item["classification"] == "Confirmed"
        assert item["quotation"] == "Home and About pages"
        follow = next(q for q in result["questions"] if "maybe a blog" in q["text"])
        assert follow["text"] == (
            "You mentioned “maybe a blog”. Should that be included, or left out?"
        )
        added = next(i for i in result["items"] if i["id"] == follow["item_id"])
        assert added["label"] == "Confirm: maybe a blog"
        assert added["classification"] == "Missing" and added["quotation"] is None
        # Correcting with the same unsure part does not add it twice.
        respond(client, base, pages, "Home and About pages, maybe a blog.", "edit")
        state = client.post(f"{base}/questions/generate").json()
        assert sum("maybe a blog" in q["text"] for q in state["questions"]) == 1
        # The follow-up takes a plain yes or no.
        settled = respond(client, base, follow, "No, leave it out.")
        item = next(i for i in settled["items"] if i["id"] == follow["item_id"])
        assert item["classification"] == "Confirmed"
        assert item["quotation"] == "No, leave it out."


@pytest.mark.parametrize(
    ("answer", "label", "specific", "unsure"),
    [
        ("Home and About pages, maybe a blog", "Pages", True, ["maybe a blog"]),
        # Hedges both, so nothing is saved.
        ("maybe a blog and a contact page", "Pages", False, []),
        # A definite part after the hedge would be lost, so ask again.
        ("Home, maybe a blog, Contact", "Pages", False, []),
        # One-value decisions are never split.
        ("20 October 2027, but not sure", "Deadline", False, []),
        ("₹40,000, maybe ₹60,000", "Budget", False, []),
        # A follow-up takes yes or no.
        ("Yes, include it", "Confirm: maybe a blog", True, []),
        ("No, leave it out", "Confirm: maybe a blog", True, []),
    ],
)
def test_which_answers_count_as_partial(answer, label, specific, unsure):
    verdict = assess(answer, label, {})
    assert verdict.specific is specific
    assert verdict.unsure_parts == unsure


def test_an_all_hedged_answer_is_not_saved(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "h.db"))) as client:
        base, questions = session(client)
        pages = questions["Pages"]
        result = respond(client, base, pages, "maybe a blog")
        item = next(i for i in result["items"] if i["id"] == pages["item_id"])
        assert item["classification"] != "Confirmed" and result["follow_ups"] == []
        asked = next(q for q in result["questions"] if q["id"] == pages["id"])
        assert asked["text"].startswith("You said “maybe a blog”.")


@pytest.mark.parametrize(
    ("answer", "label", "reason"),
    [
        # The Hinglish word alone makes these approximate.
        ("lagbhag ₹30,000", "Budget", "unsure"),
        ("shayad ₹40,000", "Budget", "unsure"),
        ("kareeb 25 October 2027", "Deadline", "unsure"),
        # The same values without it are specific.
        ("₹30,000", "Budget", None),
        ("25 October 2027", "Deadline", None),
        # "tak" means by or up to: an exact date with it is exact.
        ("30 October 2027 tak chahiye", "Deadline", None),
        ("Max ₹50,000 in total", "Budget", None),
        # A festival is still not a date.
        ("Diwali tak", "Deadline", "missing:deadline"),
    ],
)
def test_mixed_language_approximations(answer, label, reason):
    verdict = assess(answer, label, {})
    assert verdict.reason == reason
    assert verdict.specific is (reason is None)


def test_approximate_request_wording_stays_unclear(tmp_path):
    request = (
        "Mujhe ek website chahiye for my tuition classes. Students should be "
        "able to download notes. Budget 20k tak."
    )
    with TestClient(create_app(Settings(database_path=tmp_path / "r.db"))) as client:
        sid = client.post("/sessions", json={"original_request": request}).json()[
            "session"
        ]["id"]
        items = client.post(f"/sessions/{sid}/analyse").json()["items"]
        budget = [i for i in items if "20k" in (i.get("quotation") or "")]
        assert budget, items
        assert all(i["classification"] != "Confirmed" for i in budget)
        assert all("vague_wording" in i["review_reasons"] for i in budget)


def test_vague_words_next_to_a_quote_count():
    from app.evidence.quote_check import quote_check
    from app.services.analysis import APPROXIMATE as VAGUE
    from app.services.analysis import around

    text = "Students should download notes. Budget 20k tak. Launch in March."
    assert VAGUE.search(around(text, quote_check(text, "Budget 20k")))
    text = "We can spend around ₹40,000 on this."
    assert VAGUE.search(around(text, quote_check(text, "₹40,000")))
    # A vague word in the next sentence does not count.
    text = "Budget ₹20,000. Make it simple."
    assert not VAGUE.search(around(text, quote_check(text, "Budget ₹20,000")))
    # Quality words beside a quote do not make the quoted thing vague.
    text = "Build a modern website quickly."
    assert not VAGUE.search(around(text, quote_check(text, "website")))


def test_only_amounts_and_dates_take_a_neighbouring_approximation(tmp_path):
    request = "I need a website for around 200 students. Budget around ₹40,000."
    with TestClient(create_app(Settings(database_path=tmp_path / "n.db"))) as client:
        sid = client.post("/sessions", json={"original_request": request}).json()[
            "session"
        ]["id"]
        items = client.post(f"/sessions/{sid}/analyse").json()["items"]
        site = [i for i in items if (i.get("quotation") or "") == "website"]
        assert all("vague_wording" not in i["review_reasons"] for i in site)
