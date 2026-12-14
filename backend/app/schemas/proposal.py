from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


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


class ProposalPhase(BaseModel):
    name: str
    steps: list[ProposalStep]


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
    counts: ProposalCounts
    final_prompt: str
