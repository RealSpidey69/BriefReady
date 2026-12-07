import httpx
import pytest


@pytest.fixture(autouse=True)
def offline_providers(monkeypatch):
    """Tests must never consume real keys or make real provider requests."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("ANALYSIS_MAX_CHARS", "20000")

    def deny_network(*args, **kwargs):
        raise AssertionError("Real HTTP requests are forbidden in tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", deny_network)
