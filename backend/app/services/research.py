import json
import re
from importlib.resources import files
from pathlib import Path
from sqlite3 import Connection

from pydantic import BaseModel, Field, ValidationError

from app.evidence.retriever import MockEmbedder, cosine_similarity
from app.llm.providers import Provider, ProviderError
from app.schemas.domain import (
    Classification,
    Item,
    Session,
    SourceDocument,
    SourceType,
)
from app.schemas.research import (
    KnowledgeEntry,
    ResearchReference,
    ResearchResult,
    ResearchTopic,
)
from app.services.analysis import SUSPICIOUS, clean_question
from app.services.answers import decision_kind
from app.services.research_web import fetch_reference
from app.services.storage import Storage

KB_PATH = Path(__file__).resolve().parents[2] / "data" / "kb"
MAX_AI_TOPICS = 3


class AITopic(BaseModel):
    label: str = ""
    question: str = ""


class AIChecklist(BaseModel):
    topics: list[AITopic] = Field(default_factory=list, max_length=10)


def _words(label: str) -> set[str]:
    return {word[:5] for word in re.findall(r"[a-z]{4,}", label.casefold())}


def covered(topic: ResearchTopic, labels: list[str]) -> bool:
    """Whether an existing decision already covers a research topic."""
    kind = decision_kind(topic.item_label)
    for label in labels:
        if label.casefold() == topic.item_label.casefold():
            return True
        if kind is not None and decision_kind(label) == kind:
            return True
        if _words(label) & _words(topic.item_label):
            return True
    return False


class Researcher:
    def __init__(
        self,
        storage: Storage,
        *,
        web_enabled: bool,
        provider: Provider | None = None,
    ):
        self.storage = storage
        self.web_enabled = web_enabled
        # Optional AI checklist for any project type; only suggestions.
        self.provider = provider
        self.entries = [
            KnowledgeEntry.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted(KB_PATH.glob("*.json"))
        ]
        self.embedder = MockEmbedder()
        self.vectors = self.embedder.encode(
            [" ".join([entry.name, *entry.terms]) for entry in self.entries]
        )

    def _retrieve(self, text: str) -> KnowledgeEntry | None:
        # Match topical terms before ranking so hash collisions can't produce
        # a reference for a completely unrelated request.
        query = text.casefold()
        relevant = [
            index
            for index, entry in enumerate(self.entries)
            if any(
                re.search(rf"(?<!\w){re.escape(term)}(?!\w)", query)
                for term in entry.terms
            )
        ]
        if not relevant:
            return None
        scores = cosine_similarity(self.embedder.encode([query])[0], self.vectors)
        return self.entries[max(relevant, key=lambda index: scores[index])]

    def _latest(self, connection: Connection, session_id: str) -> ResearchResult | None:
        for source in reversed(
            self.storage._list(connection, SourceDocument, session_id)
        ):
            if source.source_type == SourceType.RESEARCH:
                try:
                    return ResearchResult.model_validate_json(source.text)
                except ValidationError:
                    continue
        return None

    def run(self, session_id: str) -> ResearchResult:
        entry = self._retrieve(
            self.storage.get_session(session_id).original_request.text
        )
        result = ResearchResult(
            web_status="skipped" if self.web_enabled else "disabled"
        )
        if entry:
            result.domain = entry.name
            result.topics = entry.topics
            result.reference = ResearchReference(
                publisher=entry.publisher, url=entry.url
            )
            if self.web_enabled:
                try:
                    # Only the fixed URL from the KB crosses the network.
                    result.reference.excerpt = fetch_reference(str(entry.url))
                    result.web_status = "available"
                except (ImportError, OSError, ValueError):
                    result.web_status = "unavailable"
        # Decisions are added only to an analysed session, alongside its items.
        analysed = self.storage.get_analysis(session_id) is not None
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            if self._latest(connection, session_id) != result:
                source = self.storage._write(
                    connection,
                    SourceDocument(
                        session_id=session_id,
                        source_type=SourceType.RESEARCH,
                        text=result.model_dump_json(
                            exclude={"added_decisions", "ai_added"}
                        ),
                    ),
                    insert=True,
                )
                self.storage._audit(connection, source, "research_recorded", "system")
            if entry and analysed:
                result.added_decisions = self._add_decisions(
                    connection, session_id, entry
                )
        if analysed:
            result.ai_added = self._add_ai_topics(session_id)
        return result

    def _live(self) -> bool:
        return getattr(self.provider, "name", "mock") != "mock"

    def _add_ai_topics(self, session_id: str) -> list[str]:
        """Ask the AI once what projects like this usually forget.

        The call happens outside any transaction. Every topic is checked by
        rules before it is added, and it is added as an open decision with no
        evidence, exactly like a curated research topic.
        """
        if not self._live():
            return []
        items = self.storage.list(Item, session_id)
        if any("ai_suggested" in item.review_reasons for item in items):
            return []
        request = self.storage.get_session(session_id).original_request.text
        topics = self._ask_ai(request, [item.label for item in items])
        if not topics:
            return []
        added = []
        with self.storage.transaction() as connection:
            labels = [
                item.label for item in self.storage._list(connection, Item, session_id)
            ]
            for label, question in topics:
                topic = ResearchTopic(item_label=label, title=label, question=question)
                if covered(topic, labels):
                    continue
                item = self.storage._write(
                    connection,
                    Item(
                        session_id=session_id,
                        type="decision",
                        label=label,
                        classification=Classification.MISSING,
                        source_type=SourceType.RESEARCH,
                        needs_review=True,
                        review_reasons=[
                            "research_suggested",
                            "ai_suggested",
                            "decision_unresolved",
                        ],
                        suggested_question=question,
                    ),
                    insert=True,
                )
                self.storage._audit(connection, item, "research_ai_added", "system")
                labels.append(label)
                added.append(label)
                if len(added) == MAX_AI_TOPICS:
                    break
        return added

    def _ask_ai(self, request: str, labels: list[str]) -> list[tuple[str, str]]:
        system = files("app.llm").joinpath("prompts/research-checklist-v1.txt")
        system = system.read_text() + json.dumps(AIChecklist.model_json_schema())
        user = json.dumps(
            {"request": request[:6000], "existing_decisions": labels[:60]},
            ensure_ascii=True,
        )
        for attempt in range(2):
            try:
                raw = self.provider.complete(system, user)
                if len(raw) > 10_000:
                    raise ValueError("Output too long")
                checklist = AIChecklist.model_validate_json(raw)
            except ProviderError:
                return []
            except ValueError:
                if attempt == 0:
                    system += "\nReturn only valid JSON matching the schema."
                continue
            kept = []
            for topic in checklist.topics:
                label = " ".join(topic.label.split()).strip(" .:")
                label = label[:1].upper() + label[1:]
                question = clean_question(topic.question)
                if (
                    3 <= len(label) <= 40
                    and question
                    and not SUSPICIOUS.search(label)
                    and not re.search(r"[<>{}`?]|https?://", label)
                ):
                    kept.append((label, question))
            return kept[:MAX_AI_TOPICS]
        return []

    def _add_decisions(
        self, connection: Connection, session_id: str, entry: KnowledgeEntry
    ) -> list[str]:
        """Add research topics the analysis missed as open decisions.

        They are Missing items from research: they carry no client evidence,
        so only a verified client answer can make them Confirmed scope.
        """
        labels = [
            item.label for item in self.storage._list(connection, Item, session_id)
        ]
        added = []
        for topic in entry.topics:
            if covered(topic, labels):
                continue
            label = topic.item_label[:1].upper() + topic.item_label[1:]
            item = self.storage._write(
                connection,
                Item(
                    session_id=session_id,
                    type="decision",
                    label=label,
                    classification=Classification.MISSING,
                    source_type=SourceType.RESEARCH,
                    needs_review=True,
                    review_reasons=["research_suggested", "decision_unresolved"],
                    suggested_question=topic.question,
                ),
                insert=True,
            )
            self.storage._audit(connection, item, "research_decision_added", "system")
            labels.append(label)
            added.append(label)
        return added

    def question_hints(self, connection: Connection, session_id: str) -> dict[str, str]:
        latest = self._latest(connection, session_id)
        if not latest:
            return {}
        # Read the wording from the curated file. Live content never becomes
        # a prompt, question, or source of scope.
        entry = next(
            (entry for entry in self.entries if entry.name == latest.domain), None
        )
        return (
            {topic.item_label: topic.question for topic in entry.topics}
            if entry
            else {}
        )
