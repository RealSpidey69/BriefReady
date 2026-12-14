import json
import time
from typing import Literal, Protocol

import httpx

from app.config import Settings
from app.schemas.analysis import AnalysisProposal

ErrorKind = Literal["rate_limited", "unavailable", "invalid"]
MAX_RETRY_AFTER = 300
# Provider overload or a passing server fault ("high demand"): worth a quick retry.
BUSY_STATUSES = frozenset({500, 502, 503, 504})


class ProviderError(RuntimeError):
    """Sanitized provider failure; never expose credentials or response bodies.

    kind says whether the provider refused because of its usage limit
    (rate_limited), could not be reached or failed (unavailable), or answered
    with something unusable (invalid). retry_after is the provider's own wait
    hint in seconds, when it gave one.
    """

    def __init__(
        self,
        message: str,
        *,
        kind: ErrorKind = "invalid",
        retry_after: int | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after


def _retry_after(response: httpx.Response) -> int | None:
    try:
        seconds = float(response.headers.get("retry-after", ""))
    except ValueError:
        return None
    return max(1, min(int(seconds + 0.999), MAX_RETRY_AFTER))


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> str: ...


class HTTPProvider:
    # Waits (seconds) before retrying a busy reply; then the error is reported.
    retry_delays: tuple[float, ...] = (1.0, 2.0)
    sleep = staticmethod(time.sleep)

    def __init__(
        self,
        key: str,
        model: str,
        timeout: float = 30,
        transport: httpx.BaseTransport | None = None,
        output_schema: dict | None = None,
    ):
        self.key = key
        self.model = model
        self.timeout = timeout
        self.transport = transport
        self.output_schema = output_schema or AnalysisProposal.model_json_schema()

    def post(self, url: str, headers: dict, body: dict) -> dict:
        """Send one request, retrying briefly while the provider is overloaded."""
        for delay in (*self.retry_delays, None):
            try:
                return self._post_once(url, headers, body)
            except ProviderError as error:
                if delay is None or not getattr(error, "busy", False):
                    raise
                self.sleep(delay)
        raise AssertionError("unreachable")

    def _post_once(self, url: str, headers: dict, body: dict) -> dict:
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                with client.stream("POST", url, headers=headers, json=body) as response:
                    if response.status_code == 429:
                        raise ProviderError(
                            "Provider usage limit reached",
                            kind="rate_limited",
                            retry_after=_retry_after(response),
                        )
                    if response.status_code >= 400:
                        error = ProviderError(
                            "Provider request failed", kind="unavailable"
                        )
                        error.busy = response.status_code in BUSY_STATUSES
                        raise error
                    content = bytearray()
                    for chunk in response.iter_bytes(chunk_size=8192):
                        if len(content) + len(chunk) > 1_000_000:
                            raise ProviderError("Provider response exceeded limit")
                        content.extend(chunk)
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ProviderError("Invalid provider envelope")
                return data
        except httpx.HTTPError as error:
            raise ProviderError(
                "Provider request failed", kind="unavailable"
            ) from error
        except ValueError as error:
            raise ProviderError("Invalid provider envelope") from error


class OpenAIProvider(HTTPProvider):
    name = "openai"
    url = "https://api.openai.com/v1/chat/completions"
    # Reasoning models spend part of this budget before the JSON answer.
    max_tokens = 4096

    def complete(self, system: str, user: str) -> str:
        data = self.post(
            self.url,
            {"Authorization": f"Bearer {self.key}"},
            {
                "model": self.model,
                "temperature": 0,
                "max_tokens": self.max_tokens,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        try:
            choice = data["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ProviderError("Provider did not complete output")
            content = choice["message"]["content"]
            if not isinstance(content, str):
                raise ProviderError("Provider returned no text")
            return content
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError("Invalid provider envelope") from error


class GeminiProvider(OpenAIProvider):
    """Google Gemini through its OpenAI-compatible endpoint (free tier available)."""

    name = "gemini"
    url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    max_tokens = 8192


class GroqProvider(OpenAIProvider):
    """Groq through its OpenAI-compatible endpoint (free tier available)."""

    name = "groq"
    url = "https://api.groq.com/openai/v1/chat/completions"
    # Groq's free tier allows 8,000 tokens per minute and counts the reserved
    # reply size, so 8,192 would exceed it. Analyses use about 1,000.
    max_tokens = 4096


# Model IDs change often. Override with LLM_MODEL when a default is retired.
DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "claude": "claude-sonnet-4-20250514",
    # gemini-2.5-flash no longer accepts new API keys.
    "gemini": "gemini-3.5-flash-lite",
    "groq": "openai/gpt-oss-120b",
}


class ClaudeProvider(HTTPProvider):
    name = "claude"

    def complete(self, system: str, user: str) -> str:
        data = self.post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": self.key, "anthropic-version": "2023-06-01"},
            {
                "model": self.model,
                "max_tokens": 4096,
                "temperature": 0,
                "system": system,
                "messages": [{"role": "user", "content": user}],
                "tools": [
                    {
                        "name": "analyse_request",
                        "description": "Return proposed analysis JSON",
                        "input_schema": self.output_schema,
                    }
                ],
                "tool_choice": {"type": "tool", "name": "analyse_request"},
            },
        )
        try:
            if data["stop_reason"] != "tool_use":
                raise ProviderError("Provider did not complete output")
            blocks = [
                block
                for block in data["content"]
                if block.get("type") == "tool_use"
                and block.get("name") == "analyse_request"
            ]
            if len(blocks) != 1:
                raise ProviderError("Provider returned no unique analysis")
            return json.dumps(blocks[0]["input"])
        except (KeyError, TypeError, AttributeError) as error:
            raise ProviderError("Invalid provider envelope") from error


class FallbackProvider:
    """Try providers in order, moving on when one refuses or fails.

    A provider that hit its usage limit is skipped until its wait is over, so
    later requests go straight to the backup instead of waiting on it again.
    """

    def __init__(self, providers: list, cooldown: int = 60, clock=time.monotonic):
        self.providers = providers
        self.cooldown = cooldown
        self.clock = clock
        self.name = "+".join(provider.name for provider in providers)
        self.last_used: str | None = None
        self._resting: dict[str, float] = {}

    def complete(self, system: str, user: str) -> str:
        errors: list[ProviderError] = []
        now = self.clock()
        ready = [p for p in self.providers if self._resting.get(p.name, 0) <= now]
        # If every provider is resting, still try them rather than fail at once.
        for provider in ready or self.providers:
            try:
                text = provider.complete(system, user)
            except ProviderError as error:
                errors.append(error)
                if error.kind == "rate_limited":
                    wait = error.retry_after or self.cooldown
                    self._resting[provider.name] = self.clock() + wait
                continue
            self.last_used = provider.name
            return text
        raise _best(errors)


def _best(errors: list[ProviderError]) -> ProviderError:
    """The most useful error to report when every provider failed."""
    limited = [error for error in errors if error.kind == "rate_limited"]
    if limited:
        waits = [error.retry_after for error in limited if error.retry_after]
        return ProviderError(
            "All providers reached their usage limit",
            kind="rate_limited",
            retry_after=min(waits) if waits else None,
        )
    if any(error.kind == "unavailable" for error in errors):
        return ProviderError("No provider is available", kind="unavailable")
    return errors[-1] if errors else ProviderError("No provider configured")


def _build(
    settings: Settings, name: str, model: str | None, output_schema: dict | None
) -> HTTPProvider | None:
    classes = {
        "openai": (OpenAIProvider, settings.openai_api_key),
        "claude": (ClaudeProvider, settings.anthropic_api_key),
        "gemini": (GeminiProvider, settings.gemini_api_key),
        "groq": (GroqProvider, settings.groq_api_key),
    }
    choice = classes.get(name)
    if choice is None or not choice[1].get_secret_value():
        return None
    cls, key = choice
    return cls(
        key.get_secret_value(),
        model or DEFAULT_MODELS[name],
        settings.llm_timeout_seconds,
        output_schema=output_schema,
    )


def select_provider(settings: Settings, output_schema: dict | None = None) -> Provider:
    from app.llm.mock import MockProvider

    primary = _build(settings, settings.llm_provider, settings.llm_model, output_schema)
    if primary is None:
        return MockProvider()
    backup_name = settings.llm_fallback_provider
    backup = (
        _build(settings, backup_name, settings.llm_fallback_model, output_schema)
        if backup_name not in ("none", settings.llm_provider)
        else None
    )
    return FallbackProvider([primary, backup]) if backup else primary
