from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    app_name: str = "BriefReady"
    database_path: Path = Path("backend/data/briefready.sqlite3")
    llm_provider: Literal["mock", "openai", "claude", "gemini", "groq"] = "mock"
    openai_api_key: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")
    # Free-tier options. Both use the OpenAI-compatible chat completions API.
    gemini_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    llm_model: str | None = None
    # A backup provider used when the main one refuses (for example Groq's free
    # limit). Needs its own key; "none" turns the backup off.
    llm_fallback_provider: Literal["none", "openai", "claude", "gemini", "groq"] = (
        "none"
    )
    llm_fallback_model: str | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0, le=120)
    analysis_max_chars: int = Field(default=20_000, ge=1, le=100_000)
    evidence_threshold: float = Field(default=0.90, gt=0, le=1, allow_inf_nan=False)
    evidence_backend: Literal["mock", "hf"] = "mock"
    evidence_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    evidence_nli_model: str = "cross-encoder/nli-MiniLM2-L6-H768"
    evidence_local_only: bool = True
    evidence_llm_fallback: bool = False
    voice_enabled: bool = False
    voice_model: str = "tiny"
    research_enabled: bool = False
    research_web_enabled: bool = False

    request_limit_per_minute: int = Field(default=120, ge=1, le=10_000)
    request_limit_total_per_minute: int = Field(default=1000, ge=1, le=100_000)
    frontend_origin: str = ""

    @field_validator("frontend_origin")
    @classmethod
    def exact_frontend_origin(cls, value: str) -> str:
        if not value:
            return value
        target = urlsplit(value)
        localhost = target.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not target.hostname
            or target.username is not None
            or target.password is not None
            or value != f"{target.scheme}://{target.netloc}"
            or (
                target.scheme != "https" and not (target.scheme == "http" and localhost)
            )
        ):
            raise ValueError("Use an exact HTTPS frontend origin")
        return value

    @property
    def resolved_database_path(self) -> Path:
        if self.database_path.is_absolute():
            return self.database_path
        return ROOT / self.database_path
