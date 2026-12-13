from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.brief import BriefView
from app.schemas.domain import AcceptanceCriterion, Milestone


class PlanDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "edit", "reject"]
    revision: datetime
    wording: Literal["default", "review"] | None = None
    # Reviewer's own wording: a step title or a check's text. The server
    # refuses dates or numbers that the client's words do not contain.
    custom: str | None = Field(default=None, min_length=3, max_length=300)

    @model_validator(mode="after")
    def validate_wording(self) -> Self:
        changes = self.wording is not None or self.custom is not None
        if (self.action == "edit") != changes:
            raise ValueError("Wording is required for edits only")
        if self.wording is not None and self.custom is not None:
            raise ValueError("Choose a template or custom wording, not both")
        if self.custom is not None and not self.custom.strip():
            raise ValueError("Custom wording cannot be blank")
        return self


class PlanView(BaseModel):
    milestones: list[Milestone]
    criteria: list[AcceptanceCriterion]
    definition_of_done: list[AcceptanceCriterion]
    approved_definition_of_done: list[AcceptanceCriterion]


class PlanPreviewStep(BaseModel):
    phase: str
    title: str
    owner: Literal["team", "client"]


class ApproveAllResult(BaseModel):
    """The approved brief and its fully approved plan, from one action."""

    brief: BriefView
    plan: PlanView
