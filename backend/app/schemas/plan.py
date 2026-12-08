from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.schemas.domain import AcceptanceCriterion, Milestone


class PlanDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "edit", "reject"]
    revision: datetime
    wording: Literal["default", "review"] | None = None

    @model_validator(mode="after")
    def validate_wording(self) -> Self:
        if (self.action == "edit") != (self.wording is not None):
            raise ValueError("Wording is required for edits only")
        return self


class PlanView(BaseModel):
    milestones: list[Milestone]
    criteria: list[AcceptanceCriterion]
    definition_of_done: list[AcceptanceCriterion]
    approved_definition_of_done: list[AcceptanceCriterion]
