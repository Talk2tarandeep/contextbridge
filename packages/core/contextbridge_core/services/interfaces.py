"""What the services need from infrastructure. Infra classes satisfy these structurally, so the
infrastructure layer never imports the services layer (ADR-001 layering).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from contextbridge_core.domain.auth import ApiTokenRecord, LoginLinkRecord, UserRecord
from contextbridge_core.infra.ratelimit import RateDecision
from contextbridge_core.schema.auth import Role
from contextbridge_core.schema.extraction import ExtractionResult


class Clock(Protocol):
    def now(self) -> datetime: ...


class UserStore(Protocol):
    def add(self, user: UserRecord) -> None: ...
    def save(self, user: UserRecord) -> None: ...
    def get(self, user_id: str) -> UserRecord | None: ...
    def get_by_email(self, email: str) -> UserRecord | None: ...
    def get_local_owner(self) -> UserRecord | None: ...


class LoginLinkStore(Protocol):
    def add(self, link: LoginLinkRecord) -> None: ...
    def consume(self, code_hash: str, now: datetime) -> LoginLinkRecord | None: ...


class MembershipReader(Protocol):
    def role_of(self, project_id: str, user_id: str) -> Role | None: ...


class ApiTokenStore(Protocol):
    def add(self, token: ApiTokenRecord) -> None: ...
    def get_by_hash(self, token_hash: str) -> ApiTokenRecord | None: ...
    def get(self, token_id: str) -> ApiTokenRecord | None: ...
    def list_for_user(self, user_id: str) -> list[ApiTokenRecord]: ...
    def touch_last_used(self, token_id: str, now: datetime) -> None: ...
    def revoke(self, token_id: str, now: datetime) -> bool: ...


class RateLimiter(Protocol):
    def hit(self, key: str, *, limit: int, window: timedelta) -> RateDecision: ...


ProviderStatus = Literal["ok", "invalid_output", "refused", "timeout", "error"]


@dataclass(frozen=True)
class ProviderResult:
    """One extraction call's outcome (PLAN §9.1 stage 7/8, §6.6 ``llm_interactions``)."""

    status: ProviderStatus
    extraction: ExtractionResult | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    error_code: str | None = None
    error_message: str | None = None


class ExtractionProvider(Protocol):
    """``HeuristicProvider``, ``AnthropicProvider``, and ``OpenAICompatibleProvider`` all satisfy
    this (PLAN §5). No tools, temperature 0, and the caller (``ImportService``) always validates
    the result locally regardless of what the provider claims (§9.1)."""

    name: str

    def extract_chunk(
        self, chunk_index: int, chunk_text: str, *, repair_hint: str | None = None
    ) -> ProviderResult: ...
