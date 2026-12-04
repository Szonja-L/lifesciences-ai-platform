"""Application settings, loaded from environment variables (and an optional local .env file).

Secrets are never hard-coded. Missing optional values are `None`, never silently
replaced by a made-up default (CLAUDE.md rules 8 and 10).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from lifesciences_platform.common.validation.engine import DEFAULT_MAX_MANIFEST_ROWS

AppEnv = Literal["dev", "test", "prod"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
# Values of the Messages API `output_config.effort` (checked 2026-12-03, ADR 0014).
LLMEffort = Literal["low", "medium", "high", "xhigh", "max"]

DEFAULT_MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # track-a-spec.md section 7


def default_upload_dir() -> Path:
    """In the user's home folder, so uploads never land inside the repository."""
    return Path.home() / ".lifesciences-platform" / "uploads"


class Settings(BaseSettings):
    """Typed settings. Environment variable names match the field names (case-insensitive)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # `.env.example` ships empty values; treat "" as "not set" instead of a parse error.
        env_ignore_empty=True,
    )

    app_env: AppEnv = "dev"
    log_level: LogLevel = "INFO"

    database_url: SecretStr | None = None  # may contain a password, so SecretStr

    # ---- LLMClient (ADR 0014) ----
    anthropic_api_key: SecretStr | None = None
    # Fail closed: while either of these two is None, the LLMClient refuses every live call
    # (cache hits still work). Anthropic bills in USD; the cap is in EUR, and no exchange
    # rate is ever invented, so the rate must be set explicitly (for example from the ECB).
    llm_monthly_budget_eur: float | None = Field(default=None, ge=0)
    llm_eur_per_usd: float | None = Field(default=None, gt=0)
    # Model ids live here, never in code (plan section 5.4).
    llm_default_model: str = "claude-opus-5-5"
    llm_comparison_model: str = "claude-haiku-5-5"
    # Upper bound on output tokens per call, thinking included. Also bounds the budget
    # reservation, so lowering it lets more calls fit under the cap.
    llm_max_tokens: int = Field(default=16000, gt=0)
    llm_effort: LLMEffort = "medium"

    max_upload_bytes: int = Field(default=DEFAULT_MAX_UPLOAD_BYTES, gt=0)
    upload_dir: Path = Field(default_factory=default_upload_dir)
    # Most data rows a manifest may have (track-a-spec.md section 7).
    max_manifest_rows: int = Field(default=DEFAULT_MAX_MANIFEST_ROWS, gt=0)
    # Where the Streamlit screen finds the API. The API itself does not read this.
    api_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8000")

    @field_validator("upload_dir")
    @classmethod
    def _upload_dir_must_be_absolute(cls, value: Path) -> Path:
        # A relative path would resolve against wherever the server was started,
        # which during development is the repository.
        expanded = value.expanduser()
        if not expanded.is_absolute():
            raise ValueError("UPLOAD_DIR must be an absolute path (or start with ~)")
        return expanded


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, read once. Tests build `Settings(...)` directly."""
    return Settings()
