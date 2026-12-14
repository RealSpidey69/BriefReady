from app.evidence.entailment import Entailment
from app.evidence.quote_check import quote_check
from app.evidence.retriever import Retriever, eligible_sources
from app.evidence.score import diagnostic_score
from app.evidence.types import EvidenceSource, ValidationResult
from app.schemas.domain import ApprovalStatus, Classification, Item, SourceType


class EvidencePipeline:
    def __init__(
        self, retriever: Retriever, entailment: Entailment, threshold: float = 0.90
    ):
        if not 0 < threshold <= 1:
            raise ValueError("Threshold must be in (0, 1]")
        self.retriever = retriever
        self.entailment = entailment
        self.threshold = threshold

    def validate(
        self,
        item: Item,
        sources: list[EvidenceSource],
        *,
        human_approved: bool,
        claim: str | None = None,
    ) -> ValidationResult:
        reasons = []
        candidates = []
        checked = []
        conflicting = []
        supporting = None
        p = 0.0
        q = 0
        h = int(human_approved and item.approval_status == ApprovalStatus.APPROVED)
        eligible = eligible_sources(sources, item.session_id)
        source = next(
            (s.document for s in eligible if s.document.id == item.source_document_id),
            None,
        )
        if source is None:
            reasons.append("missing_or_unverified_client_source")
        elif source.source_type != item.source_type:
            reasons.append("source_type_mismatch")
        else:
            q = quote_check(source.text, item.quotation).q
            if not q:
                reasons.append("quotation_not_found")
            if q and (
                item.start is None
                or item.end is None
                or source.text[item.start : item.end] != item.quotation
            ):
                reasons.append("source_offsets_mismatch")
        if q and not reasons:
            # The label only names a category ("Payment method") and rarely
            # occurs in the client's words, so check what the client said: the
            # submitted answer for a response, the exact quotation otherwise.
            # Clause checks still catch negation and conflicting numbers.
            claim = claim or (
                item.clarification_claim or item.label
                if source.source_type == SourceType.CLIENT_RESPONSE
                else item.quotation or item.label
            )
            # Q precedes retrieval. No retrieved candidate can repair failed Q.
            try:
                candidates = self.retriever.retrieve(claim, eligible, item.session_id)
                if not candidates:
                    reasons.append("no_retrieval_candidates")
            except Exception:
                reasons.append("retrieval_unavailable")
            if not reasons:
                if len(eligible) > 32 or any(
                    len(s.document.text) > 20_000 for s in eligible
                ):
                    reasons.append("context_exceeds_validation_limit")
                else:
                    try:
                        # Check full source context, including every verified source:
                        # low cosine similarity must not hide a contradiction.
                        for entry in eligible:
                            verdict = self.entailment.classify(
                                entry.document.text, claim
                            )
                            checked.append(entry.document.id)
                            if verdict.label == "contradiction":
                                reasons.append("conflicting_client_evidence")
                                conflicting.append(entry.document.id)
                            if entry.document.id == source.id:
                                supporting = verdict
                        if supporting is None or supporting.label != "entailment":
                            reasons.append("support_not_entailed")
                        else:
                            p = supporting.confidence
                    except Exception:
                        reasons.append("entailment_unavailable")
                        p = 0.0
        # H is an explicit independent gate, never inferred from model confidence.
        if not h:
            reasons.append("human_approval_required")
        if item.classification != Classification.CONFIRMED:
            reasons.append("classification_unresolved")
        if item.needs_review and item.review_reasons != [
            "item_edited_requires_revalidation"
        ]:
            reasons.append("item_has_open_review_flags")
        score = diagnostic_score(q, h, p)
        if score < self.threshold:
            reasons.append("diagnostic_below_threshold")
        return ValidationResult(
            item_id=item.id,
            status="needs_review" if reasons else "pass",
            reasons=list(dict.fromkeys(reasons)),
            q=q,
            h=h,
            p_entailment=p,
            score=score,
            threshold=self.threshold,
            candidates=candidates,
            entailment=supporting,
            checked_source_ids=checked,
            conflicting_source_ids=conflicting,
            embedding_backend=self.retriever.embedder.name,
            entailment_backend=self.entailment.name,
        )
