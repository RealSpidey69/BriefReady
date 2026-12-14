import re
from dataclasses import dataclass, field
from sqlite3 import Connection

from app.schemas.clarification import (
    AnsweredQuestion,
    ClarificationResult,
    ClarificationState,
    DraftPreview,
    PendingClientAnswer,
    QuestionEdit,
    QuestionResponse,
)
from app.schemas.domain import (
    Answer,
    ApprovalStatus,
    AuditEvent,
    Classification,
    Item,
    Question,
    Session,
    SourceDocument,
    SourceType,
    now,
)
from app.services.analysis import SUSPICIOUS
from app.services.analysis import VAGUE as QUALITY_WORDS
from app.services.answers import PATTERNS, VAGUE, Span, decision_kind, split_answer
from app.services.export_text import inline_text
from app.services.research import Researcher
from app.services.sharing import pending_submissions
from app.services.storage import NotFoundError, Storage
from app.services.validation import Validator

QUESTIONS = {
    "pages": (10, "Which pages do you need on day one?"),
    "deadline": (20, "What date do you need it live by?"),
    "content owner": (30, "Who will supply the text and images?"),
    "project scope": (10, "What would you like us to deliver?"),
    "definition of done": (40, "What needs to be in place for you to call this done?"),
    "visual style": (50, "What should it look and feel like?"),
    "budget": (25, "What budget range should we work within?"),
}
# Priority for labels outside the table, matched on keywords in the label.
PRIORITY_HINTS = [
    (10, re.compile(r"scope|deliverable|project", re.I)),
    (20, re.compile(r"deadline|date|launch|timeline|schedule", re.I)),
    (25, re.compile(r"budget|cost|price|fee", re.I)),
    (30, re.compile(r"content|owner|asset|photo|image|copy", re.I)),
    (40, re.compile(r"done|acceptance|success|criteria", re.I)),
    (50, re.compile(r"style|design|brand|look", re.I)),
]


def question_for(item: Item, hint: str | None = None) -> tuple[int, str]:
    """Pick the priority and wording of the client question for one item."""
    rank = next(
        (rank for rank, pattern in PRIORITY_HINTS if pattern.search(item.label)), 60
    )
    priority, text = QUESTIONS.get(
        item.label.casefold(), (rank, f"What should we agree on for “{item.label}”?")
    )
    # Request-specific AI wording first, then curated research wording.
    return priority, item.suggested_question or hint or text


UNDECIDED = re.compile(
    r"(?:i\s+)?(?:don['’]t know|not sure|undecided|tbd|to be confirmed|"
    r"asap|soon|quickly|modern|simple|yes|no|maybe|n/?a|[\W_]+)[.!?]*",
    re.I,
)
HEDGED = re.compile(r"^(?:maybe\b|probably\b|not sure\b|i think\b)", re.I)
FOLLOW_UP = "Could you give a specific answer, or defer this until you know? "


@dataclass(frozen=True)
class Assessment:
    """Whether an answer settles its decision, and why not when it does not."""

    specific: bool
    reason: str | None = None
    # The answer is usable at all (not undecided, a question or unsafe), so
    # parts of it may still settle other open decisions.
    usable: bool = False
    own_span: Span | None = None
    other_spans: dict[str, Span] = field(default_factory=dict)


def assess(text: str, label: str, other_labels: dict[str, str]) -> Assessment:
    """Decide whether an answer is specific enough to settle its decision.

    Used both to save an answer and to coach someone before they save, so the
    advice and the result always agree. Reasons: undecided, unsure, question,
    unsafe, vague_words, unrelated, missing:<kind>.
    """
    # Offsets refer to the text exactly as saved, so only the checks strip it.
    stripped = text.strip()
    if not stripped or UNDECIDED.fullmatch(stripped):
        return Assessment(False, "undecided")
    if SUSPICIOUS.search(stripped):
        return Assessment(False, "unsafe")
    if HEDGED.search(stripped):
        return Assessment(False, "unsure")
    if stripped.endswith("?"):
        return Assessment(False, "question")
    own_span, other_spans = split_answer(text, label, other_labels)
    if own_span is None:
        return Assessment(False, "unrelated", True, None, other_spans)
    own = text[own_span.start : own_span.end]
    kind = decision_kind(label)
    reason = None
    if VAGUE.search(own):
        reason = "unsure"
    elif kind in (None, "design") and QUALITY_WORDS.search(own):
        reason = "vague_words"
    elif kind is not None and not PATTERNS[kind].search(own):
        reason = f"missing:{kind}"
    return Assessment(reason is None, reason, True, own_span, other_spans)


def open_others(
    storage: Storage, connection: Connection, item: Item
) -> dict[str, Item]:
    """Other undecided items in the session, by ID."""
    return {
        other.id: other
        for other in storage._list(connection, Item, item.session_id)
        if other.id != item.id and other.classification != Classification.CONFIRMED
    }


class ClarificationConflict(ValueError):
    pass


class Clarifier:
    def __init__(
        self,
        storage: Storage,
        validator: Validator,
        researcher: Researcher | None = None,
    ):
        self.storage = storage
        self.validator = validator
        self.researcher = researcher

    def _state(self, connection: Connection, session_id: str) -> ClarificationState:
        items = self.storage._list(connection, Item, session_id)
        unresolved = {
            item.id for item in items if item.classification != Classification.CONFIRMED
        }
        questions = self.storage._list(connection, Question, session_id)
        by_id = {item.id: item for item in items}
        latest = {}
        for answer in self.storage._list(connection, Answer, session_id):
            if answer.action in ("accept", "edit"):
                latest[answer.question_id] = answer
        answered = [
            AnsweredQuestion(
                id=q.id,
                text=q.text.removeprefix(FOLLOW_UP),
                item_id=q.item_id,
                label=by_id[q.item_id].label,
                answer=latest[q.id].text,
                quotation=by_id[q.item_id].quotation,
            )
            for q in questions
            if q.status == "resolved"
            and q.item_id in by_id
            and q.id in latest
            and q.item_id not in unresolved
        ]
        open_questions = sorted(
            (
                q
                for q in questions
                if q.status in ("open", "deferred") and q.item_id in unresolved
            ),
            key=lambda q: (q.status == "deferred", q.priority, q.created_at),
        )
        waiting = pending_submissions(self.storage, connection, session_id)
        return ClarificationState(
            items=items,
            questions=open_questions,
            answered=answered,
            submissions=[
                PendingClientAnswer(**waiting[q.id])
                for q in open_questions
                if q.id in waiting
            ],
        )

    def state(self, session_id: str) -> ClarificationState:
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            return self._state(connection, session_id)

    def generate(self, session_id: str) -> ClarificationState:
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            state = self._state(connection, session_id)
            questions = self.storage._list(connection, Question, session_id)
            existing = {q.item_id for q in questions}
            hints = (
                self.researcher.question_hints(connection, session_id)
                if self.researcher is not None
                else {}
            )
            answered = {
                answer.question_id
                for answer in self.storage._list(connection, Answer, session_id)
            }
            reworded = (
                {
                    event.entity_id
                    for event in self.storage._list(connection, AuditEvent, session_id)
                    if event.entity_type == "Question"
                    and event.action == "question_reworded"
                }
                if hints
                else set()
            )
            by_id = {item.id: item for item in state.items}
            # Research run after questions were generated: give still-untouched
            # questions the curated wording instead of the built-in default.
            for question in questions:
                item = by_id.get(question.item_id)
                hint = hints.get(item.label.casefold()) if item else None
                if (
                    item is None
                    or hint is None
                    or question.status != "open"
                    or question.id in answered
                    or question.id in reworded
                    or question.text != question_for(item)[1]
                    or question.text == question_for(item, hint)[1]
                ):
                    continue
                self.storage._write(
                    connection,
                    question.model_copy(
                        update={
                            "text": question_for(item, hint)[1],
                            "updated_at": now(),
                        }
                    ),
                    insert=False,
                )
            for item in state.items:
                if (
                    item.classification == Classification.CONFIRMED
                    or item.id in existing
                ):
                    continue
                priority, text = question_for(item, hints.get(item.label.casefold()))
                self.storage._write(
                    connection,
                    Question(
                        session_id=session_id,
                        item_id=item.id,
                        text=text,
                        priority=priority,
                    ),
                    insert=True,
                )
            return self._state(connection, session_id)

    def respond(
        self, session_id: str, question_id: str, response: QuestionResponse
    ) -> ClarificationResult:
        with self.storage.transaction() as connection:
            question = self.storage._get(connection, Question, question_id)
            if question.session_id != session_id or question.item_id is None:
                raise NotFoundError("Question not found")
            item = self.storage._get(connection, Item, question.item_id)
            previous = next(
                (
                    answer
                    for answer in reversed(
                        self.storage._list(connection, Answer, session_id)
                    )
                    if answer.question_id == question_id
                ),
                None,
            )
            if previous and (previous.action, previous.text) == (
                response.action,
                response.text,
            ):
                answer, also = previous, []
            else:
                correcting = question.status == "resolved"
                if correcting and response.action not in ("accept", "edit"):
                    raise ClarificationConflict(
                        "This question is answered. To change it, enter the "
                        "client's corrected answer."
                    )
                if not correcting and (
                    question.status not in ("open", "deferred")
                    or item.classification == Classification.CONFIRMED
                ):
                    raise ClarificationConflict("This question has already closed")
                answer, also = self._apply(
                    connection, question, item, response, correcting=correcting
                )
            state = self._state(connection, session_id)
        evidence = self.validator.validate_session(session_id, item_id=item.id).results[
            0
        ]
        return ClarificationResult(
            questions=state.questions,
            items=state.items,
            answered=state.answered,
            submissions=state.submissions,
            answer=answer,
            evidence=evidence,
            also_updated=also,
        )

    def _confirm(
        self,
        connection: Connection,
        item: Item,
        source: SourceDocument,
        span: Span,
    ) -> Item:
        """Confirm an item with its exact part of a verified client answer."""
        quote = source.text[span.start : span.end]
        return self.storage._write(
            connection,
            item.model_copy(
                update={
                    "classification": Classification.CONFIRMED,
                    "quotation": quote,
                    "clarification_claim": quote,
                    "start": span.start,
                    "end": span.end,
                    "source_type": source.source_type,
                    "source_document_id": source.id,
                    "quote_valid": True,
                    "proposed_quotation": None,
                    "needs_review": False,
                    "review_reasons": [],
                    "approval_status": ApprovalStatus.PROPOSED,
                    "updated_at": now(),
                }
            ),
            insert=False,
        )

    def _apply(
        self,
        connection: Connection,
        question: Question,
        item: Item,
        response: QuestionResponse,
        *,
        correcting: bool = False,
    ) -> tuple[Answer, list[str]]:
        submitted = response.action in ("accept", "edit")
        # Other open decisions this answer may also settle.
        others = open_others(self.storage, connection, item)
        verdict = (
            assess(
                response.text,
                item.label,
                {key: other.label for key, other in others.items()},
            )
            if submitted
            else Assessment(False)
        )
        concrete = verdict.usable
        own_span, other_spans = verdict.own_span, verdict.other_spans
        confirmed = verdict.specific
        if correcting and not confirmed:
            # Checked before anything is written, so a failed correction
            # leaves the earlier answer in place.
            raise ClarificationConflict(
                "Enter a specific corrected answer to this question. "
                "The earlier answer is unchanged."
            )
        source = None
        if response.text:
            source = self.storage._write(
                connection,
                SourceDocument(
                    session_id=item.session_id,
                    source_type=SourceType.CLIENT_RESPONSE,
                    text=response.text,
                ),
                insert=True,
            )
        also: list[str] = []
        if concrete and source is not None:
            self.storage._audit(connection, source, "source_verified", "user")
            if confirmed:
                self._confirm(connection, item, source, own_span)
            for other_id, span in other_spans.items():
                other = others[other_id]
                self._confirm(connection, other, source, span)
                also.append(other.label)
                self._settle_question(connection, other, source, span)
        status = {"reject": "rejected", "defer": "deferred"}.get(
            response.action, "resolved" if confirmed else "open"
        )
        prompt = question.text
        if submitted and not confirmed and not prompt.startswith(FOLLOW_UP):
            prompt = FOLLOW_UP + prompt
        self.storage._write(
            connection,
            question.model_copy(
                update={"status": status, "text": prompt, "updated_at": now()}
            ),
            insert=False,
        )
        answer = self.storage._write(
            connection,
            Answer(
                session_id=item.session_id,
                question_id=question.id,
                source_document_id=source.id if source else None,
                text=response.text,
                action=response.action,
            ),
            insert=True,
        )
        self.storage._write(
            connection,
            AuditEvent(
                session_id=item.session_id,
                entity_type="Question",
                entity_id=question.id,
                action="answer_corrected"
                if correcting
                else f"question_{response.action}",
                actor="user",
                details={
                    "answer_id": answer.id,
                    **({"wording": "suggested"} if response.suggested else {}),
                    "item_id": item.id,
                    "status": status,
                    **({"source_id": source.id} if source else {}),
                    **(
                        {"previous_source_id": item.source_document_id}
                        if correcting and item.source_document_id
                        else {}
                    ),
                    **({"also_updated": ", ".join(also)} if also else {}),
                },
            ),
            insert=True,
        )
        self.storage._invalidate_briefs(connection, item.session_id)
        return answer, also

    def _settle_question(
        self, connection: Connection, item: Item, source: SourceDocument, span: Span
    ) -> None:
        """Close another item's open question that this answer settled."""
        for question in self.storage._list(connection, Question, item.session_id):
            if question.item_id != item.id or question.status not in (
                "open",
                "deferred",
            ):
                continue
            self.storage._write(
                connection,
                question.model_copy(
                    update={
                        "status": "resolved",
                        "text": question.text.removeprefix(FOLLOW_UP),
                        "updated_at": now(),
                    }
                ),
                insert=False,
            )
            self.storage._write(
                connection,
                Answer(
                    session_id=item.session_id,
                    question_id=question.id,
                    source_document_id=source.id,
                    text=source.text[span.start : span.end],
                    action="accept",
                ),
                insert=True,
            )
            self.storage._write(
                connection,
                AuditEvent(
                    session_id=item.session_id,
                    entity_type="Question",
                    entity_id=question.id,
                    action="question_settled_by_other_answer",
                    actor="user",
                    details={"item_id": item.id, "source_id": source.id},
                ),
                insert=True,
            )

    def edit_question(
        self, session_id: str, question_id: str, edit: QuestionEdit
    ) -> ClarificationState:
        with self.storage.transaction() as connection:
            question = self.storage._get(connection, Question, question_id)
            if question.session_id != session_id:
                raise NotFoundError("Question not found")
            state = self._state(connection, session_id)
            if question.id not in {entry.id for entry in state.questions}:
                raise ClarificationConflict(
                    "Only open or deferred questions can be edited."
                )
            text = edit.text.strip()
            if question.text == text:
                return state
            if question.text != edit.previous_text:
                raise ClarificationConflict(
                    "The question changed. Refresh questions and retry."
                )
            updated = self.storage._write(
                connection,
                question.model_copy(update={"text": text, "updated_at": now()}),
                insert=False,
            )
            self.storage._audit(connection, updated, "question_reworded", "user")
            return self._state(connection, session_id)

    def export(self, session_id: str, *, markdown: bool) -> str:
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            questions = self._state(connection, session_id).questions
        heading = "Questions for the client"
        lines = [f"# {heading}" if markdown else heading, ""]
        for index, question in enumerate(questions, start=1):
            status = " (deferred)" if question.status == "deferred" else ""
            text = inline_text(question.text, markdown=markdown)
            lines.append(f"{index}. {text}{status}")
        if not questions:
            lines.append("No open or deferred questions.")
        return "\n".join(lines) + "\n"

    def draft(self, session_id: str) -> DraftPreview:
        return DraftPreview(
            fields=[
                {
                    "label": item.label,
                    "value": (item.quotation or "To be confirmed")
                    if item.classification == Classification.CONFIRMED
                    else "To be confirmed",
                }
                for item in self.storage.list(Item, session_id)
            ]
        )
