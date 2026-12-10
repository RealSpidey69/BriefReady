import re
from pathlib import Path
from sqlite3 import Connection

from pydantic import ValidationError

from app.evidence.retriever import MockEmbedder, cosine_similarity
from app.schemas.domain import Session, SourceDocument, SourceType
from app.schemas.research import KnowledgeEntry, ResearchReference, ResearchResult
from app.services.research_web import fetch_reference
from app.services.storage import Storage

KB_PATH = Path(__file__).resolve().parents[2] / "data" / "kb"


class Researcher:
    def __init__(self, storage: Storage, *, web_enabled: bool):
        self.storage = storage
        self.web_enabled = web_enabled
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
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            if self._latest(connection, session_id) != result:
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
        return result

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
