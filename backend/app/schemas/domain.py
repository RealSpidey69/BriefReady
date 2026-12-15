from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1)]


def now() -> datetime:
    return datetime.now(UTC)


class SourceType(StrEnum):
    CLIENT_REQUEST = "client_request"
    CLIENT_RESPONSE = "client_response"
    RESEARCH = "research"
    AI_PROPOSAL = "ai_proposal"


class Classification(StrEnum):
    CONFIRMED = "Confirmed"
    UNCLEAR = "Unclear"
    MISSING = "Missing"


class ApprovalStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    DEFERRED = "deferred"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: Text = Field(default_factory=lambda: str(uuid4()))
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


class ReviewedText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    text: str = Field(min_length=1, max_length=100_000)
    verified: bool

    @model_validator(mode="after")
    def require_review(self) -> Self:
        if not self.verified or not self.text.strip():
            raise ValueError("Review and verify this text before submitting it")
        return self


class Session(Record):
    title: str = "Untitled session"
    transcript: ReviewedText | None = None
    translation: ReviewedText | None = None


class SessionRecord(Record):
    session_id: Text


class SourceDocument(SessionRecord):
    source_type: SourceType
    text: Text


class Approvable(SessionRecord):
    approval_status: ApprovalStatus = ApprovalStatus.PROPOSED


class Item(Approvable):
    type: Text
    label: Text
    classification: Classification
    quotation: str | None = None
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    source_type: SourceType
    source_document_id: str | None = None
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    proposed_quotation: str | None = None
    quote_valid: bool | None = None
    clarification_claim: Text | None = None
    # AI-proposed wording for the client question; never evidence.
    suggested_question: Text | None = None

    @model_validator(mode="after")
    def evidence_shape(self) -> Self:
        positions = (self.start, self.end)
        if any(value is not None for value in positions):
            if self.start is None or self.end is None or self.end <= self.start:
                raise ValueError("Offsets must be a non-empty start/end pair")
            if not self.quotation or not self.source_document_id:
                raise ValueError("Offsets require a quotation and source document")
        if self.quotation and (
            self.start is None or self.end is None or not self.source_document_id
        ):
            raise ValueError("Quotation requires offsets and a source document")
        if (
            self.source_type in (SourceType.RESEARCH, SourceType.AI_PROPOSAL)
            and self.classification == Classification.CONFIRMED
            and self.approval_status != ApprovalStatus.APPROVED
        ):
            raise ValueError("Research and AI proposals need approval to be Confirmed")
        return self


class Question(SessionRecord):
    text: Text
    item_id: str | None = None
    # The original wording, kept when a follow-up replaces the text.
    asked: str | None = None
    priority: int = Field(default=0, ge=0)
    status: str = Field(default="open", pattern="^(open|resolved|deferred|rejected)$")


class Answer(SessionRecord):
    question_id: Text
    source_document_id: str | None = None
    text: str = ""
    action: str = Field(pattern="^(accept|edit|reject|defer)$")


class BriefField(BaseModel):
    item_id: Text
    label: Text
    value: str | None = None
    quotation: str | None = None
    source_document_id: str | None = None


class Brief(Approvable):
    fields: list[BriefField] | None = None
    content: str = ""


class ChecklistEntry(Approvable):
    brief_id: Text
    item_id: str | None = None
    label: Text
    checked: bool = False


class PlanEntry(Approvable):
    brief_id: Text
    brief_revision: datetime | None = None
    scope_item_id: str | None = None
    wording: str = "default"


class Milestone(PlanEntry):
    title: Text
    expected_output: str = ""
    # Presentation only: which phase the step belongs to, its order, and who
    # does it. Older rows default to one team-owned build phase.
    phase: str = "Build"
    position: int = Field(default=0, ge=0)
    owner: str = Field(default="team", pattern="^(team|client)$")
    # The client's exact words behind the step; expected_output holds the
    # approved brief wording, which may be a validated rewording of them.
    client_quote: str = ""


class AcceptanceCriterion(PlanEntry):
    milestone_id: str | None = None
    text: Text


class AuditEvent(SessionRecord):
    action: Text
    entity_type: Text
    entity_id: Text
    actor: Text
    details: dict[str, str] = Field(default_factory=dict)


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    original_request: str = Field(min_length=1, max_length=100_000)
    transcript: ReviewedText | None = None
    translation: ReviewedText | None = None
    title: str = Field(default="Untitled session", max_length=200)


class SessionDetail(BaseModel):
    session: Session
    original_request: SourceDocument
