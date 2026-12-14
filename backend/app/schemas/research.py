from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class ResearchTopic(BaseModel):
    item_label: str
    title: str
    question: str


class KnowledgeEntry(BaseModel):
    id: str
    name: str
    terms: list[str]
    publisher: str
    url: HttpUrl
    topics: list[ResearchTopic]


class ResearchReference(BaseModel):
    publisher: str
    url: HttpUrl
    excerpt: str | None = None


class ResearchResult(BaseModel):
    source_type: Literal["research"] = "research"
    domain: str | None = None
    topics: list[ResearchTopic] = Field(default_factory=list)
    reference: ResearchReference | None = None
    web_status: Literal["disabled", "skipped", "available", "unavailable"] = "disabled"
    # Labels of open decisions this run added because the analysis missed
    # them. Reported to the caller only; never part of the stored record.
    added_decisions: list[str] = Field(default_factory=list)
    # Labels of questions the AI checklist added. Reported only, never stored.
    ai_added: list[str] = Field(default_factory=list)
