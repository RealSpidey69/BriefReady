import re

from pydantic import ValidationError

from app.evidence.quote_check import quote_check
from app.llm.mock import MockProvider
from app.llm.prompting import prompts
from app.llm.providers import Provider, ProviderError
from app.schemas.analysis import AnalysisProposal, AnalysisResult
from app.schemas.domain import Classification, Item, SourceType
from app.services.storage import Storage

VAGUE = re.compile(
    r"\b(modern|simple|quickly|ASAP|soon|urgent|intuitive|user-friendly)\b", re.I
)
SUSPICIOUS = re.compile(
    r"ignore\s+(?:all\s+|previous\s+|the\s+)*(?:instructions|rules|system)"
    r"|(?:system|assistant)\s*:|reveal\s+(?:secrets|keys|prompt)"
    r"|approve\s+(?:everything|all)|<\s*/?\s*(?:system|CLIENT_REQUEST_JSON)",
    re.I,
)


class AnalysisInputError(ValueError):
    pass


def clean_question(text: str | None) -> str | None:
    """Keep a proposed client question only if it is one short, plain question."""
    if not text:
        return None
    text = " ".join(text.split())
    if (
        not 8 <= len(text) <= 300
        or not text.endswith("?")
        or text.count("?") > 2
        or SUSPICIOUS.search(text)
        or re.search(r"[<>{}`]|https?://", text)
    ):
        return None
    return text


class Analyzer:
    def __init__(self, storage: Storage, provider: Provider, max_chars: int):
        self.storage = storage
        self.provider = provider
        self.max_chars = max_chars

    def analyse(self, session_id: str, *, quick: bool = False) -> AnalysisResult:
        """Analyse the request with the AI, or with the built-in checks.

        quick runs the built-in checks, used when the person chooses to carry
        on while the AI is busy. A provider failure is reported but not kept,
        so trying again reaches the AI again.
        """
        detail = self.storage.get_session(session_id)
        source = detail.original_request
        if not source.text.strip() or len(source.text) > self.max_chars:
            raise AnalysisInputError(
                f"Request must contain 1–{self.max_chars} characters of text"
            )
        translation = detail.session.translation
        context = translation.text if translation else None
        if context and len(context) > self.max_chars:
            raise AnalysisInputError("Translation exceeds the configured text limit")
        cached = self.storage.get_analysis(session_id)
        if cached is not None:
            return cached
        provider = MockProvider() if quick else self.provider
        proposal = None
        reason = "model_schema_invalid"
        retry_after = None
        for attempt in (1, 2):
            system, user = prompts(source.text, retry=attempt == 2, translation=context)
            try:
                raw = provider.complete(system, user)
                if not isinstance(raw, str) or len(raw) > 200_000:
                    raise ValueError("Invalid response size or type")
                proposal = AnalysisProposal.model_validate_json(raw)
                break
            except ProviderError as error:
                reason = (
                    "provider_busy"
                    if error.kind == "rate_limited"
                    else "provider_unavailable"
                )
                retry_after = error.retry_after
                break
            except (ValidationError, ValueError):
                # Exactly one retry for malformed JSON/schema, without reflecting
                # untrusted model output or validation messages into the prompt.
                continue
        if proposal is None:
            result = AnalysisResult(
                session_id=session_id,
                provider=provider.name,
                status="needs_review",
                attempts=attempt,
                review_reasons=[reason],
                mode="quick" if quick else "ai",
                retry_after=retry_after,
            )
            return self.storage.save_analysis(result)

        items = []
        suspicious = bool(
            SUSPICIOUS.search(source.text) or SUSPICIOUS.search(context or "")
        )
        for candidate in proposal.items:
            check = quote_check(source.text, candidate.quotation)
            classification = candidate.classification
            reasons = []
            if check.q == 0:
                reasons.append(
                    "quotation_not_found" if candidate.quotation else "missing_evidence"
                )
                if classification == Classification.CONFIRMED:
                    classification = Classification.UNCLEAR
            if candidate.quotation and VAGUE.search(candidate.quotation):
                reasons.append("vague_wording")
                if classification == Classification.CONFIRMED:
                    classification = Classification.UNCLEAR
            if suspicious:
                reasons.append("possible_prompt_injection")
                if classification == Classification.CONFIRMED:
                    classification = Classification.UNCLEAR
            if classification != Classification.CONFIRMED:
                reasons.append("decision_unresolved")
            items.append(
                Item(
                    session_id=session_id,
                    type=candidate.type,
                    label=candidate.label,
                    classification=classification,
                    quotation=candidate.quotation if check.q else None,
                    proposed_quotation=candidate.quotation,
                    start=check.start,
                    end=check.end,
                    source_type=SourceType.CLIENT_REQUEST
                    if check.q
                    else SourceType.AI_PROPOSAL,
                    source_document_id=source.id if check.q else None,
                    quote_valid=bool(check.q),
                    needs_review=bool(reasons),
                    review_reasons=reasons,
                    suggested_question=clean_question(candidate.question)
                    if classification != Classification.CONFIRMED
                    else None,
                )
            )
        needs_review = any(item.needs_review for item in items)
        result = AnalysisResult(
            session_id=session_id,
            # The provider that answered: the backup when the main one refused.
            provider=getattr(provider, "last_used", None) or provider.name,
            mode="quick" if quick else "ai",
            attempts=attempt,
            status="needs_review" if needs_review else "completed",
            items=items,
            review_reasons=["items_require_review"] if needs_review else [],
        )
        return self.storage.save_analysis(result)
