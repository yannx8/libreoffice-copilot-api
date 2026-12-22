from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # hide_input_in_errors keeps secrets out of the startup error message.
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_ttl_minutes: int = Field(default=60, ge=1, le=1440)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    demo_password: SecretStr = SecretStr("")

    workspace_dir: Path = REPO_ROOT / "workspace"
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    office_timeout_seconds: int = Field(default=60, ge=5, le=300)

    # Both providers run on this computer. Only the adapter in app/adapters/ai.py knows the difference.
    ai_provider: Literal["lmstudio", "ollama"] = "lmstudio"
    ai_url: str = "http://127.0.0.1:11498"
    ai_model: str = "google/gemma-4-e4b"
    ai_api_key: SecretStr = SecretStr("")
    ai_timeout_seconds: int = Field(default=180, ge=5, le=600)
    languagetool_url: str = "http://127.0.0.1:8081"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
