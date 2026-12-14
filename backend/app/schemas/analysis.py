from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import Classification, Item


class ProposedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=500)
    classification: Classification
    quotation: str | None = Field(max_length=20_000)
    # A plain-language question for the client about this item. It is wording
    # only: it never counts as evidence and never changes the classification.
    question: str | None = Field(default=None, max_length=300)


class AnalysisProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ProposedItem] = Field(min_length=1, max_length=100)


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    provider: str
    prompt_version: str = "analyse-v2"
    status: Literal["completed", "needs_review"]
    attempts: int = Field(ge=1, le=2)
    items: list[Item] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    # "quick": the built-in checks ran instead of AI, at the person's request.
    mode: Literal["ai", "quick"] = "ai"
    # When the AI was busy, the provider's own wait hint in seconds.
    retry_after: int | None = None
