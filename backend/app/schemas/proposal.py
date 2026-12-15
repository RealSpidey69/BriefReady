from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.changes import ScopeChange


class VagueSpan(BaseModel):
    """A vague phrase in the original request, by Unicode character offsets."""

    start: int
    end: int
    text: str
    label: str
    resolved: bool


class Requirement(BaseModel):
    label: str
    value: str
    source: Literal["request", "answer"]
    client_quote: str


class OpenDecision(BaseModel):
    label: str
    question: str | None = None


class ProposalStep(BaseModel):
    number: int
    title: str
    owner: Literal["team", "client"]
    agreed: str
    client_quote: str
    # The freelancer's own estimate, when they added one.
    days: float | None = None
    price: float | None = None


class ProposalPhase(BaseModel):
    name: str
    steps: list[ProposalStep]


class ProposalEstimate(BaseModel):
    """The freelancer's price and timeline. Typed by them, never generated."""

    currency: str
    day_rate: float | None = None
    total_days: float
    total_price: float | None = None
    total_price_text: str | None = None
    weeks: str | None = None
    estimated: int
    priceable: int
    budget_text: str | None = None
    fits: bool | None = None
    over_by_text: str | None = None


class ProposalCounts(BaseModel):
    words_before: int
    words_after: int
    confirmed: int
    decisions: int
    vague_found: int
    vague_resolved: int


class ProposalView(BaseModel):
    """Everything the comparison panel and the printable proposal show.

    All content comes from stored records: the client's words, the brief,
    open questions and approved plan steps. Nothing here is generated text
    except fixed template wording.
    """

    generated_on: date
    status: Literal["DRAFT - not approved", "APPROVED"]
    title: str
    original_request: str
    vague_spans: list[VagueSpan] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    open_decisions: list[OpenDecision] = Field(default_factory=list)
    plan: list[ProposalPhase] = Field(default_factory=list)
    done_when: list[str] = Field(default_factory=list)
    estimate: ProposalEstimate | None = None
    # Scope changes since the brief was last approved (a revised plan).
    changes: list[ScopeChange] = Field(default_factory=list)
    counts: ProposalCounts
    final_prompt: str
