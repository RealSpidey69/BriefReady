from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Commitment(BaseModel):
    """A plan step or acceptance check a change touches."""

    kind: Literal["step", "check"]
    text: str


class ScopeChange(BaseModel):
    item_id: str
    label: str
    kind: Literal["corrected", "answered"]
    # What the requirement said before: the earlier answer, or the client's
    # original wording when the question was still open.
    previous: str | None = None
    current: str
    evidence: str = "Client answer"
    changed_at: datetime
    # Commitments from the last approved plan that need fresh approval.
    affected: list[Commitment] = Field(default_factory=list)
    # True when the requirement had no step or check before.
    new_scope: bool = False


class ChangeReport(BaseModel):
    """Changes to agreed scope since the brief was last approved."""

    approved_at: datetime | None = None
    changes: list[ScopeChange] = Field(default_factory=list)
