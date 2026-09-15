"""Core settings, read from environment variables prefixed ``CB_`` (and from ``.env``)."""

from pathlib import Path
from typing import Final, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_BYTES: Final = 32


def _default_data_dir() -> Path:
    return Path.home() / ".contextbridge"


class CoreSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CB_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    mode: Literal["local", "cloud"] = "local"
    # Local mode keeps its secret and its SQLite database here. Created with mode 0700.
    data_dir: Path = Field(default_factory=_default_data_dir)
    # Empty: SQLite at <data_dir>/contextbridge.db. Or postgresql://user:password@host:port/db.
    # A secret because it can contain a password: it is never logged or printed.
    database_url: SecretStr | None = None
    # Required in cloud mode. In local mode a random secret is generated in data_dir on first run.
    jwt_secret: SecretStr | None = None
    session_ttl_minutes: int = Field(default=480, ge=5, le=24 * 60)
    login_link_ttl_minutes: int = Field(default=5, ge=1, le=30)
    # Cloud password sign-in only (PLAN §18.3): a short-lived access JWT plus a rotating refresh
    # token, instead of the single 8-hour session local mode uses.
    access_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_ttl_days: int = Field(default=7, ge=1, le=30)
    log_format: Literal["console", "json"] = "console"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Extraction providers (PLAN §5, §9.1, §14.2's "set ANTHROPIC_API_KEY or OPENAI_API_KEY").
    # These read the SDKs' own standard, un-prefixed variable names (`validation_alias`), so a key
    # already set for other tools is picked up without CB_-specific configuration. Never stored in
    # the database (§5: "Removed from MVP").
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    anthropic_model: str = "claude-opus-5"
    openai_compatible_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENAI_API_KEY"
    )
    # ContextBridge-specific: which OpenAI-compatible server to call, and which model. Both fall
    # back to OpenAI's own hosted API when only OPENAI_API_KEY is set.
    openai_compatible_base_url: str | None = Field(
        default=None, validation_alias="CB_OPENAI_BASE_URL"
    )
    openai_compatible_model: str = Field(default="gpt-4o-mini", validation_alias="CB_OPENAI_MODEL")

    @model_validator(mode="after")
    def _check_secret(self) -> Self:
        if self.jwt_secret is not None:
            if len(self.jwt_secret.get_secret_value().encode("utf-8")) < MIN_SECRET_BYTES:
                raise ValueError(f"CB_JWT_SECRET must be at least {MIN_SECRET_BYTES} bytes long")
        elif self.mode == "cloud":
            raise ValueError("CB_JWT_SECRET is required when CB_MODE=cloud")
        return self
