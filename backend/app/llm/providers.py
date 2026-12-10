import json
from typing import Protocol

import httpx

from app.config import Settings
from app.schemas.analysis import AnalysisProposal


class ProviderError(RuntimeError):
    """Sanitized provider failure; never expose credentials or response bodies."""


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> str: ...


class HTTPProvider:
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
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                with client.stream("POST", url, headers=headers, json=body) as response:
                    response.raise_for_status()
                    content = bytearray()
                    for chunk in response.iter_bytes(chunk_size=8192):
                        if len(content) + len(chunk) > 1_000_000:
                            raise ProviderError("Provider response exceeded limit")
                        content.extend(chunk)
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ProviderError("Invalid provider envelope")
                return data
        except (httpx.HTTPError, ValueError) as error:
            raise ProviderError("Provider request failed") from error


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
    "gemini": "gemini-2.5-flash",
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


def select_provider(settings: Settings, output_schema: dict | None = None) -> Provider:
    from app.llm.mock import MockProvider

    classes = {
        "openai": (OpenAIProvider, settings.openai_api_key),
        "claude": (ClaudeProvider, settings.anthropic_api_key),
        "gemini": (GeminiProvider, settings.gemini_api_key),
        "groq": (GroqProvider, settings.groq_api_key),
    }
    choice = classes.get(settings.llm_provider)
    if choice is None or not choice[1].get_secret_value():
        return MockProvider()
    cls, key = choice
    return cls(
        key.get_secret_value(),
        settings.llm_model or DEFAULT_MODELS[settings.llm_provider],
        settings.llm_timeout_seconds,
        output_schema=output_schema,
    )
