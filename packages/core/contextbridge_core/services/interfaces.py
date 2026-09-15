"""What the services need from infrastructure. Infra classes satisfy these structurally, so the
infrastructure layer never imports the services layer (ADR-001 layering).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, Protocol

from contextbridge_core.domain.auth import (
    ApiTokenRecord,
    LoginLinkRecord,
    RefreshTokenRecord,
    UserRecord,
)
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


class RefreshTokenStore(Protocol):
    """Cloud password sign-in only (PLAN §18.3, §19 Phase 16)."""

    def add(self, token: RefreshTokenRecord) -> None: ...
    def get_by_hash(self, token_hash: str) -> RefreshTokenRecord | None: ...
    def revoke(self, token_id: str, now: datetime) -> None: ...
    def revoke_family(self, family_id: str, now: datetime) -> None: ...


class AuditWriter(Protocol):
    """Append an audit entry (PLAN §18.4, §19 Phase 16 acceptance 3). Plain fields rather than an
    ``Actor``, because some events this records — a failed login, an anonymous ``authz.denied`` —
    have no fully-formed, authenticated ``Actor`` to hand over."""

    def record(
        self,
        entry_id: str,
        project_id: str | None,
        *,
        actor_kind: Literal["user", "token", "system"],
        actor_user_id: str | None,
        actor_token_id: str | None,
        action: str,
        now: datetime,
        entity_type: str | None = None,
        entity_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> None: ...


class RateLimiter(Protocol):
    def hit(self, key: str, *, limit: int, window: timedelta) -> RateDecision: ...


class EventPublisher(Protocol):
    """PLAN §19 Phase 17: a project-scoped fact happened (a commit, a Git sync, a new conflict, an
    import job's progress). The core has no idea whether anything is listening — MCP and the CLI
    pass a no-op (``infra.events.NullEventPublisher``); ``apps/api`` is the one adapter that has a
    real audience (a WebSocket connection registry), so it is the only one that supplies a real
    implementation. ``data`` is already JSON-safe (built from Pydantic models via
    ``model_dump(mode="json")`` at the call site) so the adapter never needs to know this event's
    shape ahead of time."""

    def publish(self, *, project_id: str, event: str, data: dict[str, Any]) -> None: ...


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
