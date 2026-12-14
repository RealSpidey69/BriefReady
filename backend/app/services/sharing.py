"""Private client answer links.

A link is an append-only audit event holding a random token, separate from the
session ID, so a client can answer open questions without seeing the
workspace. Client answers are stored as unverified client responses: they are
not evidence until the workspace user reviews one and chooses to use it.
"""

import secrets

from pydantic import BaseModel, Field

from app.schemas.domain import (
    AuditEvent,
    Classification,
    Item,
    Question,
    Session,
    SourceDocument,
    SourceType,
)
from app.services.storage import NotFoundError, Storage

LINK_CREATED = "share_link_created"
LINK_REVOKED = "share_link_revoked"
SUBMITTED = "client_answer_submitted"
DISMISSED = "client_answer_dismissed"


class ShareLink(BaseModel):
    token: str | None = None


class ClientQuestion(BaseModel):
    id: str
    text: str


class ClientView(BaseModel):
    request: str
    questions: list[ClientQuestion]


class ClientAnswer(BaseModel):
    question_id: str = Field(min_length=1, max_length=100)
    text: str = Field(default="", max_length=2000)
    suggested: bool = False


class ClientSubmission(BaseModel):
    answers: list[ClientAnswer] = Field(min_length=1, max_length=50)


class ClientReceipt(BaseModel):
    received: int


class ShareConflict(ValueError):
    pass


class Sharing:
    def __init__(self, storage: Storage):
        self.storage = storage

    # Workspace side -----------------------------------------------------

    def _current_token(self, connection, session_id: str) -> str | None:
        token = None
        for event in self.storage._list(connection, AuditEvent, session_id):
            if event.entity_type != "Session":
                continue
            if event.action == LINK_CREATED:
                token = event.details.get("token")
            elif event.action == LINK_REVOKED:
                token = None
        return token

    def current(self, session_id: str) -> ShareLink:
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            return ShareLink(token=self._current_token(connection, session_id))

    def create(self, session_id: str) -> ShareLink:
        """Create a new link; any earlier link for the session stops working."""
        with self.storage.transaction() as connection:
            session = self.storage._get(connection, Session, session_id)
            old = self._current_token(connection, session_id)
            if old:
                self._event(connection, session, LINK_REVOKED, "user", {})
            token = secrets.token_urlsafe(24)
            self._event(connection, session, LINK_CREATED, "user", {"token": token})
            return ShareLink(token=token)

    def revoke(self, session_id: str) -> ShareLink:
        with self.storage.transaction() as connection:
            session = self.storage._get(connection, Session, session_id)
            if self._current_token(connection, session_id):
                self._event(connection, session, LINK_REVOKED, "user", {})
            return ShareLink()

    def dismiss(self, session_id: str, question_id: str, source_id: str) -> None:
        with self.storage.transaction() as connection:
            question = self.storage._get(connection, Question, question_id)
            source = self.storage._get(connection, SourceDocument, source_id)
            if question.session_id != session_id or source.session_id != session_id:
                raise NotFoundError("Client answer not found")
            self.storage._write(
                connection,
                AuditEvent(
                    session_id=session_id,
                    entity_type="Question",
                    entity_id=question_id,
                    action=DISMISSED,
                    actor="user",
                    details={"source_id": source_id},
                ),
                insert=True,
            )

    # Client side --------------------------------------------------------

    def _session_for(self, connection, token: str) -> str:
        if not token or len(token) > 100:
            raise NotFoundError("This link is not valid")
        row = connection.execute(
            "SELECT session_id FROM audit_events "
            "WHERE json_extract(data, '$.action') = ? "
            "AND json_extract(data, '$.details.token') = ?",
            (LINK_CREATED, token),
        ).fetchone()
        if row is None or self._current_token(connection, row[0]) != token:
            raise NotFoundError("This link is not valid")
        return row[0]

    def _open_questions(self, connection, session_id: str) -> list[Question]:
        unresolved = {
            item.id
            for item in self.storage._list(connection, Item, session_id)
            if item.classification != Classification.CONFIRMED
        }
        return sorted(
            (
                q
                for q in self.storage._list(connection, Question, session_id)
                if q.status in ("open", "deferred") and q.item_id in unresolved
            ),
            key=lambda q: (q.status == "deferred", q.priority, q.created_at),
        )

    def client_view(self, token: str) -> ClientView:
        with self.storage.transaction() as connection:
            session_id = self._session_for(connection, token)
            detail = self.storage._session_detail(connection, session_id)
            return ClientView(
                request=detail.original_request.text,
                questions=[
                    ClientQuestion(id=q.id, text=q.text)
                    for q in self._open_questions(connection, session_id)
                ],
            )

    def submit(self, token: str, submission: ClientSubmission) -> ClientReceipt:
        with self.storage.transaction() as connection:
            session_id = self._session_for(connection, token)
            open_ids = {q.id for q in self._open_questions(connection, session_id)}
            answers = [a for a in submission.answers if a.text.strip()]
            if not answers:
                raise ShareConflict("Type at least one answer before sending.")
            if any(a.question_id not in open_ids for a in answers):
                raise ShareConflict(
                    "Some questions were already answered. Reload the page."
                )
            for answer in answers:
                # Unverified: no "source_verified" event, so it is not evidence.
                source = self.storage._write(
                    connection,
                    SourceDocument(
                        session_id=session_id,
                        source_type=SourceType.CLIENT_RESPONSE,
                        text=answer.text,
                    ),
                    insert=True,
                )
                self.storage._write(
                    connection,
                    AuditEvent(
                        session_id=session_id,
                        entity_type="Question",
                        entity_id=answer.question_id,
                        action=SUBMITTED,
                        actor="client",
                        details={
                            "source_id": source.id,
                            **({"wording": "suggested"} if answer.suggested else {}),
                        },
                    ),
                    insert=True,
                )
            return ClientReceipt(received=len(answers))

    def _event(self, connection, session, action, actor, details) -> None:
        self.storage._write(
            connection,
            AuditEvent(
                session_id=session.id,
                entity_type="Session",
                entity_id=session.id,
                action=action,
                actor=actor,
                details=details,
            ),
            insert=True,
        )


def pending_submissions(storage: Storage, connection, session_id: str) -> dict:
    """Latest unreviewed client answer per question, keyed by question ID."""
    sources = {s.id: s for s in storage._list(connection, SourceDocument, session_id)}
    pending: dict[str, dict] = {}
    for event in storage._list(connection, AuditEvent, session_id):
        if event.entity_type != "Question":
            continue
        source_id = event.details.get("source_id")
        if event.action == SUBMITTED and source_id in sources:
            pending[event.entity_id] = {
                "question_id": event.entity_id,
                "source_id": source_id,
                "text": sources[source_id].text,
                "submitted_at": event.created_at,
                "suggested": event.details.get("wording") == "suggested",
            }
        elif (
            event.action == DISMISSED
            and pending.get(event.entity_id, {}).get("source_id") == source_id
        ):
            pending.pop(event.entity_id)
    return pending
