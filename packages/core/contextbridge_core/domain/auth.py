"""Authentication records and pure rules (PLAN §6.4). Storage lives in the infrastructure layer."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Final

MAX_FAILED_LOGINS: Final = 5
LOCKOUT: Final = timedelta(minutes=15)
MIN_PASSWORD_LENGTH: Final = 12


@dataclass(frozen=True)
class UserRecord:
    id: str
    email: str
    display_name: str
    password_hash: str | None
    is_local_owner: bool
    is_active: bool
    failed_login_count: int
    locked_until: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class LoginLinkRecord:
    id: str
    user_id: str
    code_hash: str
    expires_at: datetime
    used_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class RefreshTokenRecord:
    """A rotating refresh token (PLAN §18.3 cloud mode, §19 Phase 16 acceptance 2).

    ``family_id`` is the ``id`` of the first token issued at login; every token minted by
    rotating that chain keeps the same ``family_id``. Presenting a token whose ``revoked_at`` is
    already set means either the legitimate rotation already happened (expected) or someone else
    is replaying a stolen token (reuse) — the caller cannot tell which, so the whole family is
    revoked on any reuse, forcing a fresh sign-in (PLAN's accepted trade-off).
    """

    id: str
    user_id: str
    family_id: str
    token_hash: str
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


def is_refresh_usable(token: RefreshTokenRecord, now: datetime) -> bool:
    return token.revoked_at is None and token.expires_at > now


@dataclass(frozen=True)
class ApiTokenRecord:
    """A project-scoped (MCP) or unscoped (CLI/other) API token (PLAN §6.4, §15.4, §18.4)."""

    id: str
    user_id: str
    name: str
    prefix: str
    token_hash: str
    client_kind: str
    scope_project_id: str | None
    permission: str
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


def is_token_usable(token: ApiTokenRecord, now: datetime) -> bool:
    if token.revoked_at is not None:
        return False
    return token.expires_at is None or token.expires_at > now


def is_locked(user: UserRecord, now: datetime) -> bool:
    return user.locked_until is not None and user.locked_until > now


def after_failed_login(user: UserRecord, now: datetime) -> UserRecord:
    """Count a failure; lock the account for LOCKOUT after MAX_FAILED_LOGINS in a row."""
    failures = user.failed_login_count + 1
    locked_until = now + LOCKOUT if failures >= MAX_FAILED_LOGINS else user.locked_until
    return replace(user, failed_login_count=failures, locked_until=locked_until, updated_at=now)


def after_successful_login(user: UserRecord, now: datetime) -> UserRecord:
    return replace(user, failed_login_count=0, locked_until=None, updated_at=now)


def password_problem(password: str) -> str | None:
    """Return why a new password is unacceptable, or None."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > 1024:
        return "Password must be at most 1024 characters."
    return None
