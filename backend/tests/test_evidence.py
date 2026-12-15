import json
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import initialize_database
from app.evidence.entailment import (
    EntailmentError,
    FallbackEntailment,
    HFEntailment,
    LLMEntailment,
    MockEntailment,
)
from app.evidence.pipeline import EvidencePipeline
from app.evidence.retriever import (
    MockEmbedder,
    Retriever,
    SentenceTransformerEmbedder,
    cosine_similarity,
)
from app.evidence.score import diagnostic_score
from app.evidence.types import EntailmentResult, EvidenceSource
from app.main import create_app
from app.schemas.domain import ApprovalStatus, Item, SessionCreate, SourceDocument
from app.services.storage import Storage
from app.services.validation import Validator, build_pipeline


def source(text, *, kind="client_request", verified=True, session_id="session"):
    return EvidenceSource(
        document=SourceDocument(session_id=session_id, source_type=kind, text=text),
        verified=verified,
    )


def item(document, *, label="Website", quote="website", approved=True):
    start = document.text.find(quote)
    return Item(
        session_id=document.session_id,
        type="requirement",
        label=label,
        classification="Confirmed",
        quotation=quote,
        start=max(0, start),
        end=max(0, start) + len(quote),
        source_type=document.source_type,
        source_document_id=document.id,
        approval_status="approved" if approved else "proposed",
    )


def pipeline(entailment=None, threshold=0.90):
    return EvidencePipeline(
        Retriever(MockEmbedder()), entailment or MockEntailment(), threshold
    )


def test_cosine_and_zero_vectors_are_finite():
    result = cosine_similarity(
        np.array([1, 0]), np.array([[1, 0], [0, 1], [-1, 0], [0, 0]])
    )
    np.testing.assert_allclose(result, [1, 0, -1, 0])
    np.testing.assert_allclose(cosine_similarity(np.zeros(2), np.ones((2, 2))), [0, 0])
    np.testing.assert_allclose(
        cosine_similarity(np.array([1e300, 0]), np.array([[1e300, 0]])), [1]
    )
    with pytest.raises(ValueError):
        cosine_similarity(np.ones(3), np.ones((2, 2)))
    with pytest.raises(ValueError):
        cosine_similarity(np.array([float("nan")]), np.ones((1, 1)))


def test_retriever_filters_sources_and_preserves_offsets():
    allowed = source("Build a website. Supply text next.")
    response = source("Need three pages.", kind="client_response")
    excluded = [
        source("website", kind="research"),
        source("website", kind="ai_proposal"),
        source("website", kind="client_response", verified=False),
        source("website", session_id="other"),
    ]
    candidates = Retriever(MockEmbedder(), top_k=10).retrieve(
        "website", [allowed, response, *excluded], "session"
    )
    assert {candidate.source_id for candidate in candidates} == {
        allowed.document.id,
        response.document.id,
    }
    by_id = {entry.document.id: entry.document.text for entry in [allowed, response]}
    for candidate in candidates:
        assert (
            by_id[candidate.source_id][candidate.start : candidate.end]
            == candidate.quotation
        )
    assert Retriever(MockEmbedder()).retrieve("website", excluded, "session") == []


@pytest.mark.parametrize(
    "premise,hypothesis,label",
    [
        ("Build a website.", "Website", "entailment"),
        ("Do not build a website.", "Website", "contradiction"),
        ("Build a website. Do not build a website.", "Website", "contradiction"),
        ("We need 3 pages.", "We need 5 pages.", "contradiction"),
        ("We need 3 pages.", "We need 3 pages.", "entailment"),
        ("Launch by 2027-01-01.", "Launch by 2027-02-01.", "contradiction"),
        ("Launch by 2027-01-01.", "Launch by 2027-01-01.", "entailment"),
        ("Build a website.", "Payment processing", "neutral"),
    ],
)
def test_mock_entailment_context(premise, hypothesis, label):
    assert MockEntailment().classify(premise, hypothesis).label == label


def test_score_and_threshold_are_diagnostic_and_configurable():
    assert diagnostic_score(1, 1, 0.95) == 0.95
    assert diagnostic_score(0, 1, 1) == 0
    assert diagnostic_score(1, 0, 1) == 0
    for value in [float("nan"), float("inf"), -1, 2]:
        with pytest.raises(ValueError):
            diagnostic_score(1, 1, value)
    with pytest.raises(ValueError):
        Settings(evidence_threshold=0)

    class LowConfidence:
        name = "test"

        def classify(self, premise, hypothesis):
            return EntailmentResult(label="entailment", confidence=0.85)

    entry = source("Build a website.")
    assert (
        pipeline(LowConfidence())
        .validate(item(entry.document), [entry], human_approved=True)
        .status
        == "needs_review"
    )
    result = pipeline(LowConfidence(), 0.8).validate(
        item(entry.document), [entry], human_approved=True
    )
    assert result.status == "pass"
    assert "not a validated probability" in result.score_label


def test_pipeline_gates_on_q_h_and_never_uses_similarity_as_proof():
    entry = source("Build a website.")
    candidate = item(entry.document)
    assert pipeline().validate(candidate, [entry], human_approved=True).status == "pass"
    no_h = pipeline().validate(candidate, [entry], human_approved=False)
    assert no_h.status == "needs_review" and no_h.score == 0
    assert "human_approval_required" in no_h.reasons
    fabricated = item(entry.document, quote="ecommerce")
    result = pipeline().validate(fabricated, [entry], human_approved=True)
    assert result.q == 0 and not result.candidates and not result.checked_source_ids
    # The label is a category heading; the claim checked is the client's exact
    # words, so a category name absent from the text does not block approval.
    paying = source("Customers pay with UPI.")
    categorised = item(paying.document, label="Payment method", quote="pay with UPI")
    result = pipeline().validate(categorised, [paying], human_approved=True)
    assert result.status == "pass"
    # Negation in the quoted clause still blocks the claim.
    refused = source("Do not build a website.")
    result = pipeline().validate(item(refused.document), [refused], human_approved=True)
    assert result.q == 1 and result.status == "needs_review"
    # An explicit claim (for example edited brief wording) is still checked.
    result = pipeline().validate(
        candidate, [entry], human_approved=True, claim="Payment processing"
    )
    assert result.q == 1 and result.status == "needs_review"
    assert "support_not_entailed" in result.reasons
    assert candidate.approval_status == "approved"  # Validation does not mutate.


def test_offsets_and_unverified_response_fail_closed():
    entry = source("Build a website.", kind="client_response", verified=False)
    result = pipeline().validate(item(entry.document), [entry], human_approved=True)
    assert result.q == 0
    entry.verified = True
    wrong = item(entry.document).model_copy(update={"start": 0, "end": 7})
    result = pipeline().validate(wrong, [entry], human_approved=True)
    assert (
        result.status == "needs_review" and "source_offsets_mismatch" in result.reasons
    )


def test_conflict_is_checked_outside_top_retrieval_candidate():
    first = source("Build a website.")
    conflicting = source("Do not build a website.", kind="client_response")
    validator = EvidencePipeline(Retriever(MockEmbedder(), top_k=1), MockEntailment())
    result = validator.validate(
        item(first.document), [first, conflicting], human_approved=True
    )
    assert len(result.candidates) == 1
    assert set(result.checked_source_ids) == {
        first.document.id,
        conflicting.document.id,
    }
    assert (
        "conflicting_client_evidence" in result.reasons
        and result.status == "needs_review"
    )


def test_model_failures_and_long_context_route_to_review():
    class Broken:
        name = "broken"

        def classify(self, premise, hypothesis):
            raise EntailmentError("unavailable")

        def encode(self, texts):
            raise RuntimeError("unavailable")

    entry = source("Build a website.")
    result = pipeline(Broken()).validate(
        item(entry.document), [entry], human_approved=True
    )
    assert "entailment_unavailable" in result.reasons
    validator = EvidencePipeline(Retriever(Broken()), MockEntailment())
    assert (
        "retrieval_unavailable"
        in validator.validate(
            item(entry.document), [entry], human_approved=True
        ).reasons
    )
    long = source("Build a website. " + "x" * 20_000)
    assert (
        "context_exceeds_validation_limit"
        in pipeline().validate(item(long.document), [long], human_approved=True).reasons
    )


def test_hf_adapter_with_stubbed_model_no_download(monkeypatch):
    calls = []

    class Tokenizer:
        model_max_length = 512

        def __call__(self, premise, hypothesis, **kwargs):
            assert kwargs["truncation"] is False
            return {"input_ids": np.ones((1, 600 if premise == "long" else 10))}

    class Model:
        config = SimpleNamespace(
            id2label={0: "neutral", 1: "contradiction", 2: "entailment"},
            max_position_embeddings=512,
        )

        def eval(self):
            pass

        def __call__(self, **kwargs):
            return SimpleNamespace(logits=np.array([[0.0, 0.0, 10.0]]))

    def load_tokenizer(*args, **kwargs):
        calls.append(kwargs)
        return Tokenizer()

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoTokenizer=SimpleNamespace(from_pretrained=load_tokenizer),
            AutoModelForSequenceClassification=SimpleNamespace(
                from_pretrained=lambda *a, **k: Model()
            ),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(
            inference_mode=nullcontext,
            softmax=lambda values, dim: np.exp(values) / np.exp(values).sum(),
        ),
    )
    model = HFEntailment("test")
    assert model.classify("Build a website.", "website").label == "entailment"
    assert calls == [{"local_files_only": True, "trust_remote_code": False}]
    with pytest.raises(EntailmentError):
        model.classify("long", "website")
    model._model.config.id2label = {0: "LABEL_0", 1: "LABEL_1", 2: "LABEL_2"}
    with pytest.raises(EntailmentError):
        model.classify("short", "website")


def test_sentence_transformer_adapter_is_lazy_and_mockable(monkeypatch):
    calls = []

    class Model:
        def __init__(self, name, **kwargs):
            calls.append((name, kwargs))

        def encode(self, texts, **kwargs):
            return np.ones((len(texts), 4))

    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=Model)
    )
    embedder = SentenceTransformerEmbedder("test")
    assert calls == []
    assert embedder.encode(["one", "two"]).shape == (2, 4)
    assert calls == [("test", {"local_files_only": True, "trust_remote_code": False})]


def test_llm_nli_json_retry_and_fallback_only_on_errors():
    class Provider:
        name = "test"

        def __init__(self):
            self.calls = []

        def complete(self, system, user):
            self.calls.append((system, user))
            return (
                "invalid"
                if len(self.calls) == 1
                else '{"label":"entailment","confidence":0.95}'
            )

    provider = Provider()
    fallback = LLMEntailment(provider)

    class Broken:
        name = "broken"

        def classify(self, premise, hypothesis):
            raise EntailmentError("failed")

    result = FallbackEntailment(Broken(), fallback).classify(
        "Build a website.", "Website"
    )
    assert result.label == "entailment" and len(provider.calls) == 2
    assert json.loads(provider.calls[0][1])["premise"] == "Build a website."
    result = FallbackEntailment(MockEntailment(), fallback).classify(
        "No website.", "Website"
    )
    assert result.label == "contradiction" and len(provider.calls) == 2


def test_integration_approval_verification_edits_and_conflicts(tmp_path):
    path = tmp_path / "evidence.sqlite3"
    initialize_database(path)
    storage = Storage(path)
    sid = storage.create_session(
        SessionCreate(original_request="Build a website.")
    ).session.id
    original = storage.get_session(sid).original_request
    candidate = storage.create(item(original, approved=False))
    validator = Validator(storage, pipeline())
    assert validator.validate_session(sid).eligible_item_ids == []
    storage.decide(Item, candidate.id, ApprovalStatus.APPROVED, actor="reviewer")
    assert validator.validate_session(sid).eligible_item_ids == [candidate.id]
    response = storage.create(
        SourceDocument(
            session_id=sid,
            source_type="client_response",
            text="Do not build a website.",
        )
    )
    # Unverified text is not proof and cannot invalidate verified evidence yet.
    assert validator.validate_session(sid).eligible_item_ids == [candidate.id]
    storage.verify_response(response.id, actor="reviewer")
    assert validator.validate_session(sid).eligible_item_ids == []
    storage.delete(SourceDocument, response.id)
    storage.update(Item, candidate.id, {"label": "Website"})
    assert validator.validate_session(sid).eligible_item_ids == []
    storage.decide(Item, candidate.id, ApprovalStatus.APPROVED, actor="reviewer")
    assert validator.validate_session(sid).eligible_item_ids == [candidate.id]
    with pytest.raises(ValueError):
        storage.verify_response(original.id, actor="reviewer")
    with pytest.raises(ValueError):
        storage.verify_response(original.id, actor="")


def test_session_change_during_validation_invalidates_result(tmp_path):
    path = tmp_path / "race.sqlite3"
    initialize_database(path)
    storage = Storage(path)
    session = storage.create_session(SessionCreate(original_request="Build a website."))
    candidate = storage.create(item(session.original_request, approved=False))
    storage.decide(Item, candidate.id, ApprovalStatus.APPROVED, actor="reviewer")

    class EditingMock(MockEntailment):
        def classify(self, premise, hypothesis):
            storage.update(Item, candidate.id, {"label": "Website"})
            return super().classify(premise, hypothesis)

    result = Validator(storage, pipeline(EditingMock())).validate_session(
        session.session.id
    )
    assert result.eligible_item_ids == []
    assert "session_changed_during_validation" in result.results[0].reasons


def test_validation_api_never_approves_golden_items(tmp_path):
    with TestClient(
        create_app(Settings(database_path=tmp_path / "api.sqlite3"))
    ) as client:
        sid = client.post(
            "/sessions", json={"original_request": "Build a modern website quickly."}
        ).json()["session"]["id"]
        client.post(f"/sessions/{sid}/analyse")
        response = client.post(f"/sessions/{sid}/validate")
        assert response.status_code == 200
        data = response.json()
        assert data["eligible_item_ids"] == [] and len(data["results"]) == 6
        assert all(
            row["h"] == 0 and row["status"] == "needs_review" for row in data["results"]
        )
        assert client.post("/sessions/missing/validate").status_code == 404
        assert build_pipeline(Settings()).entailment.name == "mock"


def test_llm_double_schema_failure_and_missing_live_provider_fail_closed():
    class InvalidProvider:
        name = "test"
        calls = 0

        def complete(self, system, user):
            self.calls += 1
            return '{"label":"entailment","confidence":NaN}'

    provider = InvalidProvider()
    with pytest.raises(EntailmentError):
        LLMEntailment(provider).classify("Website", "Website")
    assert provider.calls == 2
    provider.name = "mock"
    with pytest.raises(EntailmentError):
        LLMEntailment(provider).classify("Website", "Website")
    assert provider.calls == 2


def test_live_provider_uses_nli_output_schema(monkeypatch):
    import httpx

    from app.llm.providers import ClaudeProvider

    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body["tools"][0]["input_schema"])
        return httpx.Response(
            200,
            json={
                "stop_reason": "tool_use",
                "content": [
                    {
                        "type": "tool_use",
                        "name": "analyse_request",
                        "input": {"label": "neutral", "confidence": 0.8},
                    }
                ],
            },
        )

    provider = ClaudeProvider(
        "fake-test-key",
        "test-model",
        transport=httpx.MockTransport(handler),
        output_schema=EntailmentResult.model_json_schema(),
    )
    assert LLMEntailment(provider).classify("Website", "Payments").label == "neutral"
    assert seen == [EntailmentResult.model_json_schema()]


DONE_WHEN = (
    "Project is done when functional testing confirms cake ordering, UPI "
    "checkout, and slot booking work without errors, performance is under 2 "
    "seconds, and security scan shows no critical issues."
)


@pytest.mark.parametrize(
    ("premise", "claim", "label"),
    [
        # A negation or number elsewhere in a sentence is not a conflict.
        (DONE_WHEN, "pay with UPI", "neutral"),
        (DONE_WHEN, "pick a delivery slot", "neutral"),
        (DONE_WHEN, "Live by 12 November 2027", "neutral"),
        # Real conflicts are still caught.
        ("We don't need UPI payments.", "pay with UPI", "contradiction"),
        ("No UPI, card only.", "pay with UPI", "contradiction"),
        (
            "Home and Contact, live by 8 Nov 2099.",
            "Live by 14 March 2099.",
            "contradiction",
        ),
        (
            "The total budget is 50000 rupees.",
            "total budget is 40000 rupees",
            "contradiction",
        ),
    ],
)
def test_conflicts_need_the_same_subject_not_just_a_shared_word(premise, claim, label):
    from app.evidence.entailment import MockEntailment

    assert MockEntailment().classify(premise, claim).label == label
