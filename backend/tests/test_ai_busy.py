"""When the AI refuses: a backup provider, a clear busy result, a quick check."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import initialize_database
from app.llm.mock import MockProvider
from app.llm.prompting import prompts
from app.llm.providers import (
    FallbackProvider,
    GeminiProvider,
    GroqProvider,
    ProviderError,
    select_provider,
)
from app.main import create_app
from app.schemas.domain import SessionCreate
from app.services.analysis import Analyzer
from app.services.storage import Storage

REQUEST = "Build a modern website quickly."
ANSWER = json.dumps(
    {
        "items": [
            {
                "type": "deliverable",
                "label": "Website",
                "classification": "Confirmed",
                "quotation": "website",
            }
        ]
    }
)


def http_provider(cls, response):
    return cls("fake-test-key", "m", transport=httpx.MockTransport(lambda r: response))


def openai_reply(text):
    return httpx.Response(
        200,
        json={"choices": [{"finish_reason": "stop", "message": {"content": text}}]},
    )


@pytest.mark.parametrize(
    ("response", "kind", "wait"),
    [
        (httpx.Response(429, headers={"Retry-After": "30"}), "rate_limited", 30),
        (httpx.Response(429, headers={"Retry-After": "2.5"}), "rate_limited", 3),
        (httpx.Response(429, headers={"Retry-After": "9999"}), "rate_limited", 300),
        (httpx.Response(429), "rate_limited", None),
        (httpx.Response(503, text="private"), "unavailable", None),
        (httpx.Response(401, text="private"), "unavailable", None),
    ],
)
def test_refusals_say_why_and_how_long_to_wait(response, kind, wait):
    with pytest.raises(ProviderError) as error:
        http_provider(GroqProvider, response).complete(*prompts(REQUEST))
    assert (error.value.kind, error.value.retry_after) == (kind, wait)
    assert "private" not in str(error.value)


def test_busy_replies_are_retried_briefly_then_reported():
    replies = [httpx.Response(503), httpx.Response(502), openai_reply(ANSWER)]
    seen = []

    def handler(request):
        seen.append(request)
        return replies.pop(0)

    provider = GeminiProvider("k", "m", transport=httpx.MockTransport(handler))
    waits = []
    provider.sleep = waits.append
    assert provider.complete(*prompts(REQUEST)) == ANSWER
    assert len(seen) == 3 and waits == [1.0, 2.0]

    # Still busy after the retries: reported as unavailable.
    always = GeminiProvider(
        "k", "m", transport=httpx.MockTransport(lambda r: httpx.Response(503))
    )
    with pytest.raises(ProviderError) as error:
        always.complete(*prompts(REQUEST))
    assert error.value.kind == "unavailable"

    # A refused key or a usage limit is not retried.
    calls = []

    def refused(request):
        calls.append(request)
        return httpx.Response(401)

    with pytest.raises(ProviderError):
        GroqProvider("k", "m", transport=httpx.MockTransport(refused)).complete(
            *prompts(REQUEST)
        )
    assert len(calls) == 1


def test_timeouts_are_unavailable():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    provider = GroqProvider("k", "m", transport=httpx.MockTransport(timeout))
    with pytest.raises(ProviderError) as error:
        provider.complete(*prompts(REQUEST))
    assert error.value.kind == "unavailable"


class Scripted:
    def __init__(self, name, *outputs):
        self.name = name
        self.outputs = list(outputs)
        self.calls = 0

    def complete(self, system, user):
        self.calls += 1
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output


def test_backup_answers_and_a_limited_provider_rests():
    clock = [0.0]
    groq = Scripted(
        "groq", ProviderError("limit", kind="rate_limited", retry_after=30), ANSWER
    )
    gemini = Scripted("gemini", ANSWER, ANSWER)
    chain = FallbackProvider([groq, gemini], clock=lambda: clock[0])
    assert chain.name == "groq+gemini"
    assert chain.complete("s", "u") == ANSWER and chain.last_used == "gemini"
    # Groq is skipped while it rests, then used again.
    clock[0] = 10
    chain.complete("s", "u")
    assert (groq.calls, gemini.calls, chain.last_used) == (1, 2, "gemini")
    clock[0] = 31
    chain.complete("s", "u")
    assert (groq.calls, chain.last_used) == (2, "groq")


def test_when_all_refuse_the_shortest_wait_is_reported():
    chain = FallbackProvider(
        [
            Scripted("groq", ProviderError("x", kind="rate_limited", retry_after=40)),
            Scripted("gemini", ProviderError("y", kind="rate_limited", retry_after=20)),
        ]
    )
    with pytest.raises(ProviderError) as error:
        chain.complete("s", "u")
    assert (error.value.kind, error.value.retry_after) == ("rate_limited", 20)
    down = FallbackProvider(
        [
            Scripted("groq", ProviderError("x", kind="unavailable")),
            Scripted("gemini", ProviderError("y")),
        ]
    )
    with pytest.raises(ProviderError) as error:
        down.complete("s", "u")
    assert error.value.kind == "unavailable"


def test_backup_is_built_only_with_its_key():
    base = dict(_env_file=None, llm_provider="groq", groq_api_key="test-groq")
    assert isinstance(select_provider(Settings(**base)), GroqProvider)
    no_key = Settings(**base, llm_fallback_provider="gemini")
    assert isinstance(select_provider(no_key), GroqProvider)
    chain = select_provider(
        Settings(
            **base,
            llm_model="custom-groq",
            llm_fallback_provider="gemini",
            gemini_api_key="test-gemini",
        )
    )
    assert isinstance(chain, FallbackProvider) and chain.name == "groq+gemini"
    groq, gemini = chain.providers
    assert groq.model == "custom-groq" and isinstance(gemini, GeminiProvider)
    assert gemini.model == "gemini-3.5-flash-lite"


def test_backup_answers_through_http():
    chain = FallbackProvider(
        [
            http_provider(GroqProvider, httpx.Response(429)),
            http_provider(GeminiProvider, openai_reply(ANSWER)),
        ]
    )
    assert chain.complete(*prompts(REQUEST)) == ANSWER


@pytest.fixture
def storage(tmp_path):
    path = tmp_path / "busy.sqlite3"
    initialize_database(path)
    return Storage(path)


def test_busy_analysis_is_not_kept_and_records_who_answered(storage):
    sid = storage.create_session(SessionCreate(original_request=REQUEST)).session.id
    busy = Scripted("groq", ProviderError("x", kind="rate_limited", retry_after=25))
    result = Analyzer(storage, busy, 20000).analyse(sid)
    assert result.review_reasons == ["provider_busy"] and result.retry_after == 25
    assert result.items == []
    # Trying again reaches the AI again; the backup's name is recorded.
    chain = FallbackProvider(
        [
            Scripted("groq", ProviderError("x", kind="rate_limited")),
            Scripted("gemini", ANSWER),
        ]
    )
    done = Analyzer(storage, chain, 20000).analyse(sid)
    assert done.items and done.provider == "gemini" and done.mode == "ai"


def test_quick_check_runs_the_built_in_checks(tmp_path):
    with TestClient(create_app(Settings(database_path=tmp_path / "q.db"))) as client:
        sid = client.post("/sessions", json={"original_request": REQUEST}).json()[
            "session"
        ]["id"]
        result = client.post(f"/sessions/{sid}/analyse/review?mode=quick").json()
        assert result["mode"] == "quick" and result["items"]
        assert result["clarification"]["questions"]
        workspace = client.get(f"/sessions/{sid}/workspace").json()
        assert workspace["analysis"]["mode"] == "quick"
        assert workspace["analysis"]["provider"] == MockProvider.name
        bad = client.post(f"/sessions/{sid}/analyse/review?mode=fast")
        assert bad.status_code == 422
