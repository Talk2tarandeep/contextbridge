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
    log_format: Literal["console", "json"] = "console"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @model_validator(mode="after")
    def _check_secret(self) -> Self:
        if self.jwt_secret is not None:
            if len(self.jwt_secret.get_secret_value().encode("utf-8")) < MIN_SECRET_BYTES:
                raise ValueError(f"CB_JWT_SECRET must be at least {MIN_SECRET_BYTES} bytes long")
        elif self.mode == "cloud":
            raise ValueError("CB_JWT_SECRET is required when CB_MODE=cloud")
        return self
