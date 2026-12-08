from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.evidence.types import ValidationResult
from app.schemas.domain import Answer, Item, Question


class QuestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "edit", "reject", "defer"]
    text: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def require_answer(self) -> Self:
        if self.action in ("accept", "edit") and not self.text.strip():
            raise ValueError("Accept and edit require the client's answer")
        return self


class ClarificationState(BaseModel):
    questions: list[Question]
    items: list[Item]


class ClarificationResult(ClarificationState):
    answer: Answer
    evidence: ValidationResult


class DraftPreview(BaseModel):
    status: Literal["DRAFT - not approved"] = "DRAFT - not approved"
    fields: list[dict[str, str]]
