"""API adapter settings, read from environment variables prefixed ``CB_API_`` (and ``.env``)."""

import os
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CB_API_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8787, ge=1, le=65535)
    # Base URL printed in sign-in links. Defaults to http://<host>:<port>.
    public_url: str | None = None
    # Browser origins allowed to call the API with the session cookie (JSON list in env).
    web_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    # Host header values accepted (DNS-rebinding protection). Ports are ignored.
    allowed_hosts: list[str] = ["127.0.0.1", "localhost", "[::1]"]
    # Where the browser lands after a successful sign-in link.
    post_login_redirect: str = "http://127.0.0.1:5173/"
    # Secure cookies need HTTPS; enable in cloud deployments.
    cookie_secure: bool = False
    # FastAPI's interactive tracebacks on an unhandled exception. Never appropriate once the API
    # is reachable from outside localhost (PLAN §19 Phase 19 acceptance 4) — see manage.py's
    # `validate_production_settings`, which refuses to start in cloud mode with this on.
    debug: bool = False
    max_body_bytes: int = Field(default=256 * 1024, ge=1024)
    max_import_body_bytes: int = Field(default=2 * 1024 * 1024, ge=1024)

    @model_validator(mode="after")
    def _default_public_url(self) -> Self:
        if self.public_url is None:
            # Render injects this for every web service — the real https:// public URL, not just
            # a hostname — so a Render deploy needs no manual CB_API_PUBLIC_URL at all unless a
            # custom domain overrides it later. Harmless everywhere else: the variable simply
            # isn't set, and this falls through to the local-dev default.
            self.public_url = os.environ.get("RENDER_EXTERNAL_URL") or (
                f"http://{self.host}:{self.port}"
            )
        self.public_url = self.public_url.rstrip("/")
        return self

    @property
    def allowed_origins(self) -> frozenset[str]:
        """Origins trusted for cookie-authenticated, state-changing requests."""
        own = urlsplit(self.public_url or "")
        origins = {origin.rstrip("/") for origin in self.web_origins}
        if own.scheme and own.netloc:
            origins.add(f"{own.scheme}://{own.netloc}")
        return frozenset(origins)
