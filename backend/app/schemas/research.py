from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class ResearchReference(BaseModel):
    publisher: str
    url: HttpUrl
    excerpt: str | None = None


class ResearchTopic(BaseModel):
    item_label: str
    title: str
    question: str
    # Stable ID such as "e-commerce/returns-and-refunds"; empty in records
    # stored before suggestions waited for the team.
    id: str = ""
    # Why projects like this need the decision, in one sentence.
    why: str = ""
    # Where the advice comes from; none for an AI suggestion.
    source: ResearchReference | None = None
    # The request words that brought this suggestion up.
    matched: str | None = None
    kind: Literal["curated", "ai"] = "curated"
    # Reported only: whether the team asked it, dismissed it or not yet.
    status: Literal["open", "asked", "dismissed"] | None = None


class KnowledgeEntry(BaseModel):
    id: str
    name: str
    terms: list[str]
    # Words that hint at this type but also appear elsewhere ("pay", "app"):
    # two are needed, or one when no other type matched a strong term.
    weak: list[str] = Field(default_factory=list)
    # Phrases that contain a term but mean something else ("web app").
    exclude: list[str] = Field(default_factory=list)
    # A general entry (websites) ranks after specific ones (shops, apps).
    generic: bool = False
    publisher: str
    url: HttpUrl
    topics: list[ResearchTopic]


class ResearchResult(BaseModel):
    source_type: Literal["research"] = "research"
    # The best-matching project type, and every type that matched.
    domain: str | None = None
    domains: list[str] = Field(default_factory=list)
    # Suggestions only: nothing becomes a question until the team asks it.
    topics: list[ResearchTopic] = Field(default_factory=list)
    reference: ResearchReference | None = None
    web_status: Literal["disabled", "skipped", "available", "unavailable"] = "disabled"
    # The AI checklist was already asked for this session.
    ai_checked: bool = False


class SuggestionAction(BaseModel):
    action: Literal["ask", "dismiss"]
