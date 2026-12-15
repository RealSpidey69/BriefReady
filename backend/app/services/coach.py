"""Help people turn a vague answer into a specific one before they save it.

Rules decide whether an answer is specific, using the same check that saving
uses, so the advice always matches the result. Only when an answer is vague
does a live AI provider suggest better wording; every suggestion is checked by
the same rules and is only an offer. Nothing counts until the person saves it.
"""

import json
import re
from datetime import date, timedelta
from importlib.resources import files

from pydantic import BaseModel, Field

from app.llm.providers import Provider, ProviderError
from app.schemas.domain import Item, Question
from app.services.analysis import SUSPICIOUS
from app.services.answers import PATTERNS, decision_kind
from app.services.clarification import assess, open_others
from app.services.sharing import Sharing
from app.services.storage import NotFoundError, Storage

MESSAGES = {
    "undecided": "It doesn’t decide anything yet.",
    "unsure": "It sounds unsure (words like “maybe” or “soon”).",
    "question": "It asks a question instead of answering.",
    "unsafe": "It contains text that looks like instructions to the system.",
    "vague_words": "Words like “modern” or “simple” mean different things to "
    "different people.",
    "unrelated": "It answers a different question.",
    "missing:deadline": "It doesn’t give a date. A date lets us plan the work.",
    "missing:budget": "It doesn’t give an amount or a range.",
    "missing:pages": "It doesn’t name the pages or screens.",
    "missing:inputs": "It doesn’t say who supplies the content.",
    "missing:done": "It doesn’t say when the work counts as done.",
    "missing:design": "It doesn’t name a colour, style or example.",
}
NEEDS = {
    "deadline": "an exact date",
    "budget": "an amount or range",
    "pages": "the page names",
    "inputs": "who provides what",
    "done": "a “done when …” condition",
    "design": "colours or a named style",
}
EXAMPLES = {
    "budget": ["Budget is ₹40,000 in total.", "Budget is ₹35,000 to ₹45,000."],
    "pages": ["Home, Menu, Order and Contact pages."],
    "inputs": ["I will send the photos and text; you write the page copy."],
    "done": ["Done when customers can order and pay with UPI on a phone."],
    "design": ["Warm pastel colours with a clean, minimal layout."],
}
MAX_SUGGESTION = 300
# Day, month and year written in the common ways: "20 Oct 2027", "20-Oct-2027",
# "October 20, 2027", "2027-10-20", and numeric "20/10/2027" (day first).
SEP = r"[\s\-/.,]+"
DATES = re.compile(
    rf"\b(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?{SEP}(?P<m1>[A-Za-z]{{3,9}}){SEP}(?P<y1>\d{{4}})\b"
    rf"|\b(?P<m2>[A-Za-z]{{3,9}}){SEP}(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?{SEP}(?P<y2>\d{{4}})\b"
    r"|\b(?P<y3>\d{4})-(?P<m3>\d{1,2})-(?P<d3>\d{1,2})\b"
    r"|\b(?P<d4>\d{1,2})[/.\-](?P<m4>\d{1,2})[/.\-](?P<y4>\d{4})\b"
)
MONTHS = {
    name: number
    for number, name in enumerate(
        [
            "jan",
            "feb",
            "mar",
            "apr",
            "may",
            "jun",
            "jul",
            "aug",
            "sep",
            "oct",
            "nov",
            "dec",
        ],
        start=1,
    )
}


def dates_in(text: str) -> list[date]:
    """Full dates written in an answer, in any of the common formats."""
    found = []
    for match in DATES.finditer(text):
        parts = match.groupdict()
        for n in "1234":
            if parts[f"y{n}"]:
                day, month, year = parts[f"d{n}"], parts[f"m{n}"], parts[f"y{n}"]
                break
        month_number = (
            int(month) if month.isdigit() else MONTHS.get(month[:3].casefold())
        )
        try:
            found.append(date(int(year), month_number or 0, int(day)))
        except (TypeError, ValueError):
            continue
    return found


def examples(kind: str | None, today: date) -> list[str]:
    """Fixed example answers, with deadlines a few months from today."""
    if kind == "deadline":
        later = [today + timedelta(days=days) for days in (90, 120)]
        return [f"Live by {day.day} {day:%B %Y}." for day in later]
    return EXAMPLES.get(kind or "", [])


class AnswerCheck(BaseModel):
    specific: bool
    reason: str | None = None
    message: str | None = None
    needs: str | None = None
    suggestions: list[str] = Field(default_factory=list)


class AnswerText(BaseModel):
    text: str = Field(default="", max_length=2000)


class ClientAnswerText(AnswerText):
    question_id: str = Field(min_length=1, max_length=100)


class Suggestions(BaseModel):
    suggestions: list[str] = Field(default_factory=list, max_length=5)


class AnswerCoach:
    def __init__(self, storage: Storage, provider: Provider):
        self.storage = storage
        self.provider = provider
        self.sharing = Sharing(storage)

    def check_question(self, session_id: str, question_id: str, text: str):
        with self.storage.transaction() as connection:
            question = self.storage._get(connection, Question, question_id)
            if question.session_id != session_id or question.item_id is None:
                raise NotFoundError("Question not found")
            return self._context(connection, question, text)

    def check_client(self, token: str, question_id: str, text: str):
        with self.storage.transaction() as connection:
            session_id = self.sharing._session_for(connection, token)
            open_questions = {
                q.id: q for q in self.sharing._open_questions(connection, session_id)
            }
            if question_id not in open_questions:
                raise NotFoundError("Question not found")
            return self._context(connection, open_questions[question_id], text)

    def _context(self, connection, question: Question, text: str):
        item = self.storage._get(connection, Item, question.item_id)
        others = open_others(self.storage, connection, item)
        request = self.storage._session_detail(
            connection, question.session_id
        ).original_request.text
        return self.check(
            request,
            question.text,
            item.label,
            {key: other.label for key, other in others.items()},
            text,
        )

    def check(
        self,
        request: str,
        question: str,
        label: str,
        other_labels: dict[str, str],
        text: str,
    ) -> AnswerCheck:
        verdict = assess(text, label, other_labels)
        if verdict.specific:
            return AnswerCheck(specific=True)
        kind = decision_kind(label)
        reason = verdict.reason or "undecided"
        today = date.today()
        good = [
            suggestion
            for suggestion in self._suggest(request, question, text, today)
            if self._usable(suggestion, label, other_labels)
            # Never offer a date that has already passed.
            and all(day >= today for day in dates_in(suggestion))
            and not self._off_topic(suggestion, kind)
        ]
        if not good:
            good = examples(kind, today)
        return AnswerCheck(
            specific=False,
            reason=reason,
            message=MESSAGES.get(reason, MESSAGES["undecided"]),
            needs=NEEDS.get(kind or ""),
            suggestions=list(dict.fromkeys(good))[:3],
        )

    @staticmethod
    def _off_topic(suggestion: str, kind: str | None) -> bool:
        """A deadline or price the question didn't ask for.

        A suggestion for one question must not settle another decision with
        details the person never gave; that later shows up as two answers
        that disagree.
        """
        return (
            kind != "deadline"
            and bool(dates_in(suggestion) or PATTERNS["deadline"].search(suggestion))
        ) or (kind != "budget" and bool(PATTERNS["budget"].search(suggestion)))

    @staticmethod
    def _usable(suggestion: str, label: str, other_labels: dict[str, str]) -> bool:
        return (
            0 < len(suggestion) <= MAX_SUGGESTION
            and not SUSPICIOUS.search(suggestion)
            and assess(suggestion, label, other_labels).specific
        )

    def _suggest(
        self, request: str, question: str, answer: str, today: date
    ) -> list[str]:
        """Ask a live provider for better wording; no provider means none."""
        if getattr(self.provider, "name", "mock") == "mock" or not answer.strip():
            return []
        system = files("app.llm").joinpath("prompts/coach-v1.txt").read_text()
        system += json.dumps(Suggestions.model_json_schema())
        user = json.dumps(
            {
                "today": today.isoformat(),
                "request": request[:6000],
                "question": question,
                "answer": answer,
            },
            ensure_ascii=True,
        )
        for attempt in range(2):
            try:
                raw = self.provider.complete(system, user)
                if len(raw) > 10_000:
                    raise ValueError("Output too long")
                return [
                    " ".join(text.split())
                    for text in Suggestions.model_validate_json(raw).suggestions
                ]
            except ProviderError:
                return []
            except ValueError:
                if attempt == 0:
                    system += "\nReturn only valid JSON matching the schema."
        return []
