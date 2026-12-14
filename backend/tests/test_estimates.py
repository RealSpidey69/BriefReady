"""The freelancer's own price and timeline for the approved plan."""

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.providers import ProviderError
from app.main import create_app
from app.services.estimates import Estimates, money, parse_amount, weeks
from app.services.storage import Storage

BAKERY = (
    "Hi, I run a small bakery in Pune. I need an online store where customers "
    "can order cakes, pay with UPI, and pick a delivery slot. Should work on "
    "phones. Budget is 40000 INR and we want it before Diwali."
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("₹40,000", (40_000, "₹")),
        ("Budget is 40000 INR", (40_000, "₹")),
        ("around 40k", (40_000, None)),
        ("1.5 lakh rupees", (150_000, "₹")),
        ("$2,000", (2_000, "$")),
        ("Rs 35,000–45,000", (45_000, "₹")),
        ("not sure yet", None),
        ("3 pages", None),
    ],
)
def test_budget_amounts_are_read(text, expected):
    assert parse_amount(text) == expected


def test_money_and_weeks_wording():
    assert money(120000, "₹") == "₹1,20,000"
    assert money(1234567, "$") == "$1,234,567"
    assert weeks(0) is None
    assert weeks(3) == "about 1 week"
    assert weeks(5.5) == "about 1 week"
    assert weeks(12) == "about 2.5 weeks"


def approved(client):
    sid = client.post("/sessions", json={"original_request": BAKERY}).json()["session"][
        "id"
    ]
    root = f"/sessions/{sid}"
    client.post(f"{root}/analyse")
    brief = client.post(f"{root}/brief/refine").json()
    return root, brief


def test_estimate_totals_budget_and_proposal(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "e.db"))) as client:
        root, brief = approved(client)
        # Nothing to estimate before approval.
        assert client.get(f"{root}/estimates").status_code == 409
        client.post(f"{root}/approve", json={"revision": brief["revision"]})

        view = client.get(f"{root}/estimates").json()
        assert view["included"] is True and view["currency"] == "₹"
        assert view["budget"] == 40_000 and view["total_price"] is None
        team = [s for s in view["steps"] if s["owner"] == "team"]
        assert len(team) >= 3
        # No estimate yet: the proposal has no price section.
        assert client.get(f"{root}/proposal").json()["estimate"] is None

        days = {team[0]["step_id"]: 3, team[1]["step_id"]: 2.5}
        update = {"included": True, "currency": "₹", "day_rate": 4000, "days": days}
        view = client.put(f"{root}/estimates", json=update).json()
        assert view["total_days"] == 5.5 and view["total_price"] == 22_000
        assert view["estimated"] == 2 and view["weeks"] == "about 1 week"
        assert view["fits"] is True and view["over_by"] is None
        assert view["steps"][team[0]["number"] - 1]["price"] == 12_000

        proposal = client.get(f"{root}/proposal").json()
        estimate = proposal["estimate"]
        assert estimate["total_price_text"] == "₹22,000" and estimate["fits"]
        priced = [s for p in proposal["plan"] for s in p["steps"] if s["days"]]
        assert {s["days"] for s in priced} == {3, 2.5}
        assert (
            "Estimated effort: 5.5 working days (about 1 week), total ₹22,000"
            in (proposal["final_prompt"])
        )

        # Over budget is reported, and the latest values win.
        update["day_rate"] = 10_000
        view = client.put(f"{root}/estimates", json=update).json()
        assert view["fits"] is False and view["over_by"] == 15_000
        assert client.get(f"{root}/proposal").json()["estimate"]["over_by_text"] == (
            "₹15,000"
        )

        # Leaving it out removes the section; the numbers are kept.
        update["included"] = False
        client.put(f"{root}/estimates", json=update)
        proposal = client.get(f"{root}/proposal").json()
        assert proposal["estimate"] is None
        assert "Estimated effort" not in proposal["final_prompt"]
        assert client.get(f"{root}/estimates").json()["total_days"] == 5.5

        history = [e["description"] for e in client.get(f"{root}/activity").json()]
        assert "Estimate updated" in history and "Price settings updated" in history

        # Bad values and client-owned or unknown steps are refused.
        bad = dict(update, days={team[0]["step_id"]: 0.3})
        assert client.put(f"{root}/estimates", json=bad).status_code == 422
        bad = dict(update, days={"not-a-step": 1})
        assert client.put(f"{root}/estimates", json=bad).status_code == 409
        client_steps = [s for s in view["steps"] if s["owner"] == "client"]
        if client_steps:
            bad = dict(update, days={client_steps[0]["step_id"]: 1})
            assert client.put(f"{root}/estimates", json=bad).status_code == 409
        assert client.get("/sessions/missing/estimates").status_code == 404


def test_editing_a_step_keeps_its_estimate(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "k.db"))) as client:
        root, brief = approved(client)
        plan = client.post(f"{root}/approve", json={"revision": brief["revision"]})
        milestone = next(
            m for m in plan.json()["plan"]["milestones"] if m["owner"] == "team"
        )
        step = next(
            s
            for s in client.get(f"{root}/estimates").json()["steps"]
            if s["title"] == milestone["title"]
        )
        client.put(
            f"{root}/estimates",
            json={"day_rate": 1000, "days": {step["step_id"]: 2}},
        )
        edited = client.post(
            f"{root}/plan/milestones/{milestone['id']}",
            json={
                "action": "edit",
                "revision": milestone["updated_at"],
                "custom": "Build the cake shop",
            },
        )
        assert edited.status_code == 200, edited.text
        again = next(
            m for m in edited.json()["milestones"] if m["id"] == milestone["id"]
        )
        client.post(
            f"{root}/plan/milestones/{milestone['id']}",
            json={"action": "approve", "revision": again["updated_at"]},
        )
        view = client.get(f"{root}/estimates").json()
        kept = next(s for s in view["steps"] if s["step_id"] == step["step_id"])
        assert kept["title"] == "Build the cake shop" and kept["days"] == 2


class FakeProvider:
    name = "groq"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, system, user):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply(json.loads(user)) if callable(reply) else reply


def test_ai_guide_is_checked_cached_and_optional(tmp_path):
    def answer(user):
        ids = [step["id"] for step in user["steps"]]
        return json.dumps(
            {
                "steps": [
                    {"id": ids[0], "low": 1, "high": 3, "note": "Store setup"},
                    {"id": ids[1], "low": 5, "high": 2},
                    {"id": "made-up", "low": 1, "high": 2},
                ]
            }
        )

    with TestClient(create_app(Settings(database_path=tmp_path / "g.db"))) as client:
        root, brief = approved(client)
        client.post(f"{root}/approve", json={"revision": brief["revision"]})
        # The mock provider has no guide.
        assert client.post(f"{root}/estimates/guide").json() == {
            "available": False,
            "steps": [],
        }
        sid = root.rsplit("/", 1)[1]
        storage = Storage(tmp_path / "g.db")

        provider = FakeProvider(answer)
        estimates = Estimates(storage, provider)
        guide = estimates.guide(sid)
        assert guide.available and len(guide.steps) == 1
        assert (guide.steps[0].low, guide.steps[0].high) == (1, 3)
        # Asked once per plan; a failure is not remembered.
        assert estimates.guide(sid) == guide and provider.calls == 1
        down = Estimates(storage, FakeProvider(ProviderError("down"), answer))
        assert down.guide(sid).steps == []
        assert len(down.guide(sid).steps) == 1
        # The guide never saves anything.
        assert estimates.view(sid).estimated == 0
