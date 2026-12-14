import httpx
import pytest
import requests


@pytest.fixture(autouse=True)
def offline_providers(monkeypatch):
    """Tests must never consume real keys or make real provider requests."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("ANALYSIS_MAX_CHARS", "20000")
    monkeypatch.setenv("EVIDENCE_BACKEND", "mock")
    monkeypatch.setenv("EVIDENCE_LLM_FALLBACK", "false")
    monkeypatch.setenv("RESEARCH_ENABLED", "false")
    monkeypatch.setenv("VOICE_ENABLED", "false")
    monkeypatch.setenv("RESEARCH_WEB_ENABLED", "false")
    monkeypatch.setenv("EVIDENCE_THRESHOLD", "0.90")

    def deny_network(*args, **kwargs):
        raise AssertionError("Real HTTP requests are forbidden in tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", deny_network)
    # Retries after a busy provider reply must not slow the tests down.
    from app.llm.providers import HTTPProvider

    monkeypatch.setattr(HTTPProvider, "sleep", staticmethod(lambda seconds: None))
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", deny_network)
