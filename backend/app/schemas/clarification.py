from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.evidence.types import ValidationResult
from app.schemas.domain import Answer, Item, Question


class QuestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "edit", "reject", "defer"]
    text: str = Field(default="", max_length=2000)
    # The wording came from a suggestion the person chose (and may have edited).
    suggested: bool = False

    @model_validator(mode="after")
    def require_answer(self) -> Self:
        if self.action in ("accept", "edit") and not self.text.strip():
            raise ValueError("Accept and edit require the client's answer")
        return self


class AnsweredQuestion(BaseModel):
    """A settled question, shown so the reviewer can correct its answer."""

    id: str
    text: str
    item_id: str
    label: str
    answer: str
    quotation: str | None = None


class PendingClientAnswer(BaseModel):
    """A client's answer from a shared link, waiting for the user's review."""

    question_id: str
    source_id: str
    text: str
    submitted_at: datetime
    suggested: bool = False


class ClarificationState(BaseModel):
    questions: list[Question]
    items: list[Item]
    answered: list[AnsweredQuestion] = Field(default_factory=list)
    submissions: list[PendingClientAnswer] = Field(default_factory=list)


class ClarificationResult(ClarificationState):
    answer: Answer
    evidence: ValidationResult
    # Labels of other open decisions this answer also settled.
    also_updated: list[str] = Field(default_factory=list)
    # Unsure parts of a partial answer, now asked as their own questions.
    follow_ups: list[str] = Field(default_factory=list)


class DraftPreview(BaseModel):
    status: Literal["DRAFT - not approved"] = "DRAFT - not approved"
    fields: list[dict[str, str]]


class QuestionEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)
    previous_text: str = Field(min_length=1, max_length=20_000)

    @model_validator(mode="after")
    def require_wording(self) -> Self:
        if not self.text.strip() or len(self.text.splitlines()) != 1:
            raise ValueError("Enter a nonblank, single-line question")
        return self
