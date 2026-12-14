from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import SourceDocument


class EvidenceSource(BaseModel):
    document: SourceDocument
    verified: bool = False


class EntailmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    label: Literal["entailment", "neutral", "contradiction"]
    confidence: float = Field(ge=0, le=1)


class Candidate(BaseModel):
    source_id: str
    quotation: str
    start: int
    end: int
    similarity: float


class ValidationResult(BaseModel):
    item_id: str
    status: Literal["pass", "needs_review"]
    reasons: list[str]
    q: int
    h: int
    p_entailment: float
    score: float
    threshold: float
    score_label: str = "Illustrative diagnostic, not a validated probability"
    candidates: list[Candidate] = Field(default_factory=list)
    entailment: EntailmentResult | None = None
    checked_source_ids: list[str] = Field(default_factory=list)
    # Client messages that disagree with the claim, so people can fix them.
    conflicting_source_ids: list[str] = Field(default_factory=list)
    embedding_backend: str
    entailment_backend: str


class SessionValidation(BaseModel):
    session_id: str
    results: list[ValidationResult]
    eligible_item_ids: list[str]
    note: str = "Validation never grants approval. Only passing items are eligible."
