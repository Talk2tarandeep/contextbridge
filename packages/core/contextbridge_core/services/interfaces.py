"""What the services need from infrastructure. Infra classes satisfy these structurally, so the
infrastructure layer never imports the services layer (ADR-001 layering).
"""

from datetime import datetime, timedelta
from typing import Protocol

from contextbridge_core.domain.auth import LoginLinkRecord, UserRecord
from contextbridge_core.infra.ratelimit import RateDecision
from contextbridge_core.schema.auth import Role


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


class RateLimiter(Protocol):
    def hit(self, key: str, *, limit: int, window: timedelta) -> RateDecision: ...
