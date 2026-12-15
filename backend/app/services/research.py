import json
import re
from importlib.resources import files
from pathlib import Path
from sqlite3 import Connection

from pydantic import BaseModel, Field, ValidationError

from app.evidence.retriever import MockEmbedder, cosine_similarity
from app.llm.providers import Provider, ProviderError
from app.schemas.domain import (
    AuditEvent,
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
# At most this many project types, and suggestions in all, per request.
MAX_ENTRIES = 2
MAX_SUGGESTIONS = 10
ASKED = "research_suggestion_asked"
DISMISSED = "research_suggestion_dismissed"


class SuggestionError(ValueError):
    """A suggestion that does not exist or was already asked."""


class AITopic(BaseModel):
    label: str = ""
    question: str = ""
    why: str = ""


class AIChecklist(BaseModel):
    topics: list[AITopic] = Field(default_factory=list, max_length=10)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def clean_reason(text: str) -> str:
    """One short plain sentence, or nothing."""
    text = " ".join(text.split())
    if (
        not 10 <= len(text) <= 200
        or SUSPICIOUS.search(text)
        or re.search(r"[<>{}`]|https?://", text)
    ):
        return ""
    return text if text.endswith(".") else text + "."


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
        for entry in self.entries:
            for topic in entry.topics:
                topic.id = topic.id or f"{entry.id}/{slug(topic.item_label)}"
                topic.source = topic.source or ResearchReference(
                    publisher=entry.publisher, url=entry.url
                )
        self.embedder = MockEmbedder()
        self.vectors = self.embedder.encode(
            [" ".join([entry.name, *entry.terms]) for entry in self.entries]
        )

    def _retrieve(self, text: str) -> list[tuple[KnowledgeEntry, str]]:
        """Up to two project types the request matches, best first.

        Only words in the request count, so a hash collision can never bring
        up an unrelated type. A strong term ("online store", "android") is
        enough; weak words ("pay", "app") need two, or one when no other type
        matched a strong term. Specific types (shops, apps) come before the
        general website type, then the most matched terms, then similarity.
        """
        found = []
        for index, entry in enumerate(self.entries):
            query = text
            for phrase in entry.exclude:
                pattern = rf"(?<!\w){re.escape(phrase)}(?!\w)"
                query = re.sub(pattern, " ", query, flags=re.I)
            strong, weak = (
                [
                    match
                    for term in terms
                    if (
                        match := re.search(
                            rf"(?<!\w){re.escape(term)}(?!\w)", query, re.I
                        )
                    )
                ]
                for terms in (entry.terms, entry.weak)
            )
            if strong or weak:
                words = max(strong or weak, key=lambda match: len(match.group(0)))
                found.append((index, len(strong), len(weak), words.group(0)))
        any_strong = any(row[1] for row in found)
        found = [row for row in found if row[1] or row[2] >= 2 or not any_strong]
        if not found:
            return []
        scores = cosine_similarity(
            self.embedder.encode([text.casefold()])[0], self.vectors
        )
        found.sort(
            key=lambda row: (
                self.entries[row[0]].generic,
                -row[1],
                -(row[1] + row[2]),
                -scores[row[0]],
            )
        )
        return [(self.entries[row[0]], row[3]) for row in found][:MAX_ENTRIES]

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

    def _record(
        self, connection: Connection, session_id: str, result: ResearchResult
    ) -> None:
        if self._latest(connection, session_id) == result:
            return
        source = self.storage._write(
            connection,
            SourceDocument(
                session_id=session_id,
                source_type=SourceType.RESEARCH,
                text=result.model_dump_json(),
            ),
            insert=True,
        )
        self.storage._audit(connection, source, "research_recorded", "system")

    def run(self, session_id: str) -> ResearchResult:
        """Find decisions projects like this often miss, as suggestions.

        Nothing is added to the session: the team chooses which suggestions
        to ask (see ``respond``).
        """
        request = self.storage.get_session(session_id).original_request.text
        matches = self._retrieve(request)
        result = ResearchResult(
            web_status="skipped" if self.web_enabled else "disabled"
        )
        if matches:
            first = matches[0][0]
            result.domain = first.name
            result.domains = [entry.name for entry, _ in matches]
            result.reference = ResearchReference(
                publisher=first.publisher, url=first.url
            )
            if self.web_enabled:
                try:
                    # Only the fixed URL from the KB crosses the network.
                    result.reference.excerpt = fetch_reference(str(first.url))
                    result.web_status = "available"
                except (ImportError, OSError, ValueError):
                    result.web_status = "unavailable"
        analysed = self.storage.get_analysis(session_id) is not None
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            previous = self._latest(connection, session_id)
            labels = [
                item.label for item in self.storage._list(connection, Item, session_id)
            ]
            known = self._statuses(connection, session_id)
            topics: list[ResearchTopic] = []
            for entry, words in matches:
                for topic in entry.topics:
                    # Skip what the analysis already covers, unless the team
                    # already acted on this suggestion.
                    # Between checklists only identical labels are the same
                    # decision ("Order notifications" is not "Push
                    # notifications").
                    if (topic.id not in known and covered(topic, labels)) or any(
                        other.item_label == topic.item_label for other in topics
                    ):
                        continue
                    topics.append(topic.model_copy(update={"matched": words}))
            result.topics = topics[:MAX_SUGGESTIONS]
            if previous is not None:
                # Keep earlier AI suggestions; the AI is asked once.
                result.ai_checked = previous.ai_checked
                result.topics += [t for t in previous.topics if t.kind == "ai"]
            self._record(connection, session_id, result)
        if analysed and not result.ai_checked and self._live():
            ai = self._ai_topics(session_id, request, result.topics)
            with self.storage.transaction() as connection:
                result = result.model_copy(
                    update={"ai_checked": True, "topics": result.topics + ai}
                )
                self._record(connection, session_id, result)
        return self.view(session_id, result)

    def view(self, session_id: str, result: ResearchResult | None = None):
        """The latest research with each suggestion's status."""
        with self.storage.transaction() as connection:
            return self._view(connection, session_id, result)

    def _view(
        self,
        connection: Connection,
        session_id: str,
        result: ResearchResult | None = None,
    ) -> ResearchResult | None:
        result = result or self._latest(connection, session_id)
        if result is None:
            return None
        statuses = self._statuses(connection, session_id)
        return result.model_copy(
            update={
                "topics": [
                    topic.model_copy(update={"status": statuses.get(topic.id, "open")})
                    for topic in result.topics
                    if topic.id
                ]
            }
        )

    def _statuses(self, connection: Connection, session_id: str) -> dict[str, str]:
        """Asked or dismissed, per suggestion; the latest choice wins."""
        statuses = {}
        for event in self.storage._list(connection, AuditEvent, session_id):
            if event.entity_type == "ResearchSuggestion":
                statuses[event.entity_id] = (
                    "asked" if event.action == ASKED else "dismissed"
                )
        return statuses

    def respond(self, session_id: str, topic_id: str, action: str) -> ResearchResult:
        """Ask a suggestion as a clarification question, or set it aside."""
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            latest = self._latest(connection, session_id)
            topic = next(
                (t for t in (latest.topics if latest else []) if t.id == topic_id),
                None,
            )
            if topic is None:
                raise SuggestionError("That suggestion is not in this session.")
            status = self._statuses(connection, session_id).get(topic_id)
            if status == "asked":
                raise SuggestionError("That suggestion was already asked.")
            if action == "ask":
                self._add_decision(connection, session_id, topic)
            if action == "ask" or status != "dismissed":
                self.storage._write(
                    connection,
                    AuditEvent(
                        session_id=session_id,
                        entity_type="ResearchSuggestion",
                        entity_id=topic_id,
                        action=ASKED if action == "ask" else DISMISSED,
                        actor="user",
                        details={"label": topic.title, "why": topic.why},
                    ),
                    insert=True,
                )
            return self._view(connection, session_id)

    def _live(self) -> bool:
        return self.provider is not None and self.provider.name != "mock"

    def _ai_topics(
        self, session_id: str, request: str, curated: list[ResearchTopic]
    ) -> list[ResearchTopic]:
        """Ask the AI once what projects like this usually forget.

        The call happens outside any transaction. Every topic is checked by
        rules, and it stays a suggestion until the team asks it.
        """
        labels = [item.label for item in self.storage.list(Item, session_id)]
        labels += [topic.item_label for topic in curated]
        kept = []
        for label, question, why in self._ask_ai(request, labels):
            topic = ResearchTopic(
                id=f"ai/{slug(label)}",
                item_label=label,
                title=label,
                question=question,
                why=why,
                kind="ai",
            )
            if covered(topic, labels):
                continue
            labels.append(label)
            kept.append(topic)
        return kept[:MAX_AI_TOPICS]

    def _ask_ai(self, request: str, labels: list[str]) -> list[tuple[str, str, str]]:
        system = files("app.llm").joinpath("prompts/research-checklist-v2.txt")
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
                    kept.append((label, question, clean_reason(topic.why)))
            return kept[:MAX_AI_TOPICS]
        return []

    def _add_decision(
        self, connection: Connection, session_id: str, topic: ResearchTopic
    ) -> Item:
        """An asked suggestion becomes an open decision with no evidence.

        Only a verified client answer can make it Confirmed scope.
        """
        label = topic.item_label[:1].upper() + topic.item_label[1:]
        reasons = ["research_suggested", "decision_unresolved"]
        if topic.kind == "ai":
            reasons.insert(1, "ai_suggested")
        item = self.storage._write(
            connection,
            Item(
                session_id=session_id,
                type="decision",
                label=label,
                classification=Classification.MISSING,
                source_type=SourceType.RESEARCH,
                needs_review=True,
                review_reasons=reasons,
                suggested_question=topic.question,
            ),
            insert=True,
        )
        self.storage._audit(connection, item, "research_decision_added", "user")
        return item

    def question_hints(self, connection: Connection, session_id: str) -> dict[str, str]:
        latest = self._latest(connection, session_id)
        if not latest:
            return {}
        # Read the wording from the curated files. Live content never becomes
        # a prompt, question, or source of scope.
        names = latest.domains or [latest.domain]
        by_name = {entry.name: entry for entry in self.entries}
        hints: dict[str, str] = {}
        # The best-matching type's wording wins.
        for name in names:
            for topic in by_name[name].topics if name in by_name else []:
                hints.setdefault(topic.item_label, topic.question)
        return hints
