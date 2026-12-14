"""The freelancer's own price and timeline for the approved plan.

BriefReady never invents effort or cost: the freelancer types days per step and
a day rate, and this service only adds them up and compares the total with the
client's stated budget. Values are stored as append-only audit events (the
latest wins), so there is no new table and every change is in the history.
The optional AI guide gives typical day ranges as advice and saves nothing.
"""

import json
import re
from importlib.resources import files
from sqlite3 import Connection

from pydantic import BaseModel, Field

from app.llm.providers import Provider, ProviderError
from app.schemas.domain import (
    ApprovalStatus,
    AuditEvent,
    Brief,
    Milestone,
    Session,
)
from app.schemas.estimate import (
    EstimateStep,
    EstimateUpdate,
    EstimateView,
    GuideResult,
    GuideStep,
)
from app.services.answers import decision_kind
from app.services.plan import Planner
from app.services.storage import Storage

SETTINGS = "estimate_settings_set"
STEP = "estimate_set"
CURRENCIES = {
    "₹": "₹",
    "rs": "₹",
    "inr": "₹",
    "rupee": "₹",
    "rupees": "₹",
    "$": "$",
    "usd": "$",
    "dollar": "$",
    "dollars": "$",
    "€": "€",
    "eur": "€",
    "euro": "€",
    "euros": "€",
    "£": "£",
    "gbp": "£",
    "pound": "£",
    "pounds": "£",
}
SCALES = {
    "k": 1_000,
    "thousand": 1_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "crore": 10_000_000,
    "cr": 10_000_000,
    "m": 1_000_000,
    "million": 1_000_000,
}
AMOUNT = re.compile(
    r"(?P<before>₹|\$|€|£|\brs\.?|\binr\b|\busd\b|\beur\b|\bgbp\b)?\s*"
    r"(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<scale>k|thousand|lakhs?|lacs?|crore|cr|m|million)?\b\.?\s*"
    r"(?P<after>rupees?|inr|dollars?|usd|euros?|eur|pounds?|gbp)?",
    re.I,
)


class EstimateConflict(ValueError):
    pass


def parse_amount(text: str) -> tuple[float, str | None] | None:
    """The largest amount in a budget answer, with its currency if stated.

    "₹40,000", "40k", "1.5 lakh", "$2,000", "Rs 35,000–45,000" (upper end).
    Bare numbers count only when they look like money (100 or more).
    """
    best: tuple[float, str | None] | None = None
    currency = None
    for match in AMOUNT.finditer(text):
        raw = match.group("number").replace(",", "")
        try:
            value = float(raw)
        except ValueError:
            continue
        scale = (match.group("scale") or "").casefold()
        value *= SCALES.get(scale, 1)
        mark = (match.group("before") or match.group("after") or "").casefold()
        mark = CURRENCIES.get(mark.rstrip("."))
        currency = currency or mark
        if not (scale or mark) and value < 100:
            continue
        if best is None or value > best[0]:
            best = (value, mark)
    if best is None:
        return None
    return best[0], best[1] or currency


def money(amount: float, currency: str) -> str:
    """₹1,20,000 for rupees (Indian grouping); $120,000 otherwise."""
    whole = round(amount)
    if currency != "₹":
        return f"{currency}{whole:,}"
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        digits = f"{head},{tail}"
    return f"₹{digits}"


def weeks(days: float) -> str | None:
    """Working days as weeks of five days, to the nearest half week."""
    if days <= 0:
        return None
    count = max(round(days / 5 * 2) / 2, 1)
    return "about 1 week" if count == 1 else f"about {count:g} weeks"


def _number(text: str | None) -> float | None:
    try:
        return float(text) if text else None
    except ValueError:
        return None


class Estimates:
    def __init__(self, storage: Storage, provider: Provider | None = None):
        self.storage = storage
        self.provider = provider
        self._guides: dict[tuple, GuideResult] = {}

    # Reading -------------------------------------------------------------

    def _plan(self, connection: Connection, session_id: str):
        self.storage._get(connection, Session, session_id)
        brief = next(
            (
                b
                for b in self.storage._list(connection, Brief, session_id)
                if b.fields is not None
            ),
            None,
        )
        if brief is None or brief.approval_status != ApprovalStatus.APPROVED:
            raise EstimateConflict("Approve the brief and plan first.")
        steps = [
            milestone
            for milestone in Planner(self.storage).view(connection, brief).milestones
            if milestone.approval_status == ApprovalStatus.APPROVED
        ]
        if not steps:
            raise EstimateConflict("Approve the plan steps first.")
        return brief, steps

    def _saved(self, connection: Connection, session_id: str):
        settings: dict[str, str] = {}
        days: dict[str, float | None] = {}
        for event in self.storage._list(connection, AuditEvent, session_id):
            if event.action == SETTINGS:
                settings = event.details
            elif event.action == STEP:
                days[event.entity_id] = _number(event.details.get("days"))
        return settings, days

    @staticmethod
    def _key(milestone: Milestone) -> str:
        return milestone.scope_item_id or milestone.id

    def _budget(self, brief: Brief) -> tuple[float, str | None, str] | None:
        for field in brief.fields or []:
            if decision_kind(field.label) == "budget" and field.quotation:
                text = field.value or field.quotation
                parsed = parse_amount(text)
                if parsed:
                    return parsed[0], parsed[1], text
        return None

    def build(self, connection: Connection, session_id: str) -> EstimateView:
        brief, milestones = self._plan(connection, session_id)
        settings, days = self._saved(connection, session_id)
        budget = self._budget(brief)
        currency = settings.get("currency") or (budget and budget[1]) or "₹"
        rate = _number(settings.get("day_rate"))
        steps = []
        for number, milestone in enumerate(milestones, start=1):
            client = milestone.owner == "client"
            step_days = None if client else days.get(self._key(milestone))
            steps.append(
                EstimateStep(
                    step_id=self._key(milestone),
                    number=number,
                    title=milestone.title,
                    owner="client" if client else "team",
                    days=step_days,
                    price=step_days * rate if step_days and rate else None,
                )
            )
        team = [step for step in steps if step.owner == "team"]
        estimated = [step for step in team if step.days]
        total_days = sum(step.days or 0 for step in estimated)
        total_price = total_days * rate if rate and estimated else None
        fits = over_by = None
        if budget and total_price is not None and budget[1] in (None, currency):
            fits = total_price <= budget[0]
            over_by = None if fits else total_price - budget[0]
        return EstimateView(
            included=settings.get("included", "true") == "true",
            currency=currency,
            day_rate=rate,
            steps=steps,
            estimated=len(estimated),
            priceable=len(team),
            total_days=total_days,
            total_price=total_price,
            weeks=weeks(total_days),
            budget=budget[0] if budget else None,
            budget_text=budget[2] if budget else None,
            fits=fits,
            over_by=over_by,
            guide_available=self._live(),
        )

    def view(self, session_id: str) -> EstimateView:
        with self.storage.transaction() as connection:
            return self.build(connection, session_id)

    # Writing -------------------------------------------------------------

    def update(self, session_id: str, update: EstimateUpdate) -> EstimateView:
        with self.storage.transaction() as connection:
            _, milestones = self._plan(connection, session_id)
            session = self.storage._get(connection, Session, session_id)
            team = {self._key(m): m for m in milestones if m.owner != "client"}
            unknown = set(update.days) - set(team)
            if unknown:
                raise EstimateConflict(
                    "Some steps changed or belong to the client. Reload the plan."
                )
            settings, days = self._saved(connection, session_id)
            wanted = {
                "currency": update.currency,
                "day_rate": f"{update.day_rate:g}" if update.day_rate else "",
                "included": "true" if update.included else "false",
            }
            if {key: settings.get(key, "") for key in wanted} != wanted:
                self._event(
                    connection, session_id, "Session", session.id, SETTINGS, wanted
                )
            for key, value in update.days.items():
                if days.get(key) != value:
                    self._event(
                        connection,
                        session_id,
                        "Milestone",
                        key,
                        STEP,
                        {"days": f"{value:g}" if value else ""},
                    )
            return self.build(connection, session_id)

    def _event(self, connection, session_id, entity_type, entity_id, action, details):
        self.storage._write(
            connection,
            AuditEvent(
                session_id=session_id,
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                actor="user",
                details=details,
            ),
            insert=True,
        )

    # AI rough guide ------------------------------------------------------

    def _live(self) -> bool:
        return getattr(self.provider, "name", "mock") != "mock"

    def guide(self, session_id: str) -> GuideResult:
        with self.storage.transaction() as connection:
            _, milestones = self._plan(connection, session_id)
            request = self.storage._session_detail(
                connection, session_id
            ).original_request.text
        if not self._live():
            return GuideResult(available=False)
        steps = [
            {
                "id": self._key(m),
                "title": m.title,
                "agreed": m.expected_output,
                "owner": m.owner,
            }
            for m in milestones
            if m.owner != "client"
        ]
        cache = (session_id, tuple((s["id"], s["title"]) for s in steps))
        if cache not in self._guides:
            result = GuideResult(available=True, steps=self._ask(request, steps))
            if not result.steps:
                # Nothing usable (for example the provider was down): try again
                # next time rather than remembering the failure.
                return result
            self._guides[cache] = result
        return self._guides[cache]

    def _ask(self, request: str, steps: list[dict]) -> list[GuideStep]:
        class Reply(BaseModel):
            steps: list[dict] = Field(default_factory=list, max_length=100)

        system = files("app.llm").joinpath("prompts/estimate-guide-v1.txt").read_text()
        system += json.dumps(
            {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "low": {"type": "number"},
                                "high": {"type": "number"},
                                "note": {"type": "string"},
                            },
                            "required": ["id", "low", "high"],
                        },
                    }
                },
                "required": ["steps"],
            }
        )
        user = json.dumps(
            {"request": request[:6000], "steps": steps}, ensure_ascii=True
        )
        ids = {step["id"] for step in steps}
        for attempt in range(2):
            try:
                raw = self.provider.complete(system, user)
                if len(raw) > 20_000:
                    raise ValueError("Output too long")
                found: dict[str, GuideStep] = {}
                for entry in Reply.model_validate_json(raw).steps:
                    try:
                        step = GuideStep(
                            step_id=str(entry.get("id", "")),
                            low=float(entry.get("low")),
                            high=float(entry.get("high")),
                            note=" ".join(str(entry.get("note", "")).split())[:120],
                        )
                    except (TypeError, ValueError):
                        continue
                    if (
                        step.step_id in ids
                        and step.step_id not in found
                        and 0.25 <= step.low <= step.high <= 60
                    ):
                        found[step.step_id] = step
                return list(found.values())
            except ProviderError:
                return []
            except ValueError:
                if attempt == 0:
                    system += "\nReturn only valid JSON matching the schema."
        return []
