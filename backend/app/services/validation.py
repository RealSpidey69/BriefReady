from app.config import Settings
from app.evidence.entailment import (
    FallbackEntailment,
    HFEntailment,
    LLMEntailment,
    MockEntailment,
)
from app.evidence.pipeline import EvidencePipeline
from app.evidence.retriever import MockEmbedder, Retriever, SentenceTransformerEmbedder
from app.evidence.types import EntailmentResult, SessionValidation
from app.llm.providers import select_provider
from app.services.storage import Storage


def build_pipeline(settings: Settings) -> EvidencePipeline:
    if settings.evidence_backend == "mock":
        return EvidencePipeline(
            Retriever(MockEmbedder()), MockEntailment(), settings.evidence_threshold
        )
    embedder = SentenceTransformerEmbedder(
        settings.evidence_embedding_model, local_only=settings.evidence_local_only
    )
    entailment = HFEntailment(
        settings.evidence_nli_model, local_only=settings.evidence_local_only
    )
    if settings.evidence_llm_fallback:
        provider = select_provider(settings, EntailmentResult.model_json_schema())
        entailment = FallbackEntailment(entailment, LLMEntailment(provider))
    return EvidencePipeline(
        Retriever(embedder), entailment, settings.evidence_threshold
    )


class Validator:
    def __init__(self, storage: Storage, pipeline: EvidencePipeline):
        self.storage = storage
        self.pipeline = pipeline

    def validate_session(
        self, session_id: str, *, item_id: str | None = None
    ) -> SessionValidation:
        items, sources, approvals, fingerprint = self.storage.evidence_snapshot(
            session_id
        )
        results = [
            self.pipeline.validate(item, sources, human_approved=item.id in approvals)
            for item in items
            if item_id is None or item.id == item_id
        ]
        # Model calls run outside transactions. Reject the result if any relevant
        # source/item/approval changed while validation was in progress.
        if self.storage.evidence_snapshot(session_id)[3] != fingerprint:
            for result in results:
                result.status = "needs_review"
                result.reasons.append("session_changed_during_validation")
        return SessionValidation(
            session_id=session_id,
            results=results,
            eligible_item_ids=[r.item_id for r in results if r.status == "pass"],
        )
