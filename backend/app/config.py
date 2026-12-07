from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    app_name: str = "BriefReady"
    database_path: Path = Path("backend/data/briefready.sqlite3")
    llm_provider: Literal["mock", "openai", "claude"] = "mock"
    openai_api_key: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")
    llm_model: str | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0, le=120)
    analysis_max_chars: int = Field(default=20_000, ge=1, le=100_000)

    @property
    def resolved_database_path(self) -> Path:
        if self.database_path.is_absolute():
            return self.database_path
        return ROOT / self.database_path
