"""Database-backed implementations of the auth stores in ``services/interfaces.py``.

They replace the Phase 3 in-memory stores with the same methods, so ``AuthService`` did not
change. Each call is one short transaction. Because the state now lives in the database, a
sign-in link issued by one process (``manage login-link``) works in another (the running server).
"""

from collections.abc import Callable
from datetime import datetime
from typing import Literal

from sqlalchemy.exc import IntegrityError

from contextbridge_core.domain.auth import (
    ApiTokenRecord,
    LoginLinkRecord,
    RefreshTokenRecord,
    UserRecord,
)
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.repositories import (
    ApiTokenRepository,
    AuditLogRepository,
    LoginLinkRepository,
    MembershipRepository,
    RefreshTokenRepository,
    UserRepository,
    new_audit_log,
)
from contextbridge_core.schema.auth import Role


class SqlUserStore:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, user: UserRecord) -> None:
        """Raises ValueError if the email is taken, or if a second local owner is added."""
        try:
            with self._db.transaction() as session:
                UserRepository(session).add(user)
        except IntegrityError as exc:
            raise ValueError("a user with this email (or a local owner) already exists") from exc

    def save(self, user: UserRecord) -> None:
        with self._db.transaction() as session:
            UserRepository(session).save(user)

    def get(self, user_id: str) -> UserRecord | None:
        with self._db.transaction() as session:
            return UserRepository(session).get(user_id)

    def get_by_email(self, email: str) -> UserRecord | None:
        with self._db.transaction() as session:
            return UserRepository(session).get_by_email(email)

    def get_local_owner(self) -> UserRecord | None:
        with self._db.transaction() as session:
            return UserRepository(session).get_local_owner()


class SqlLoginLinkStore:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, link: LoginLinkRecord) -> None:
        with self._db.transaction() as session:
            LoginLinkRepository(session).add(link)

    def consume(self, code_hash: str, now: datetime) -> LoginLinkRecord | None:
        with self._db.transaction() as session:
            return LoginLinkRepository(session).consume(code_hash, now)


class SqlApiTokenStore:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, token: ApiTokenRecord) -> None:
        with self._db.transaction() as session:
            ApiTokenRepository(session).add(token)

    def get_by_hash(self, token_hash: str) -> ApiTokenRecord | None:
        with self._db.transaction() as session:
            return ApiTokenRepository(session).get_by_hash(token_hash)

    def get(self, token_id: str) -> ApiTokenRecord | None:
        with self._db.transaction() as session:
            return ApiTokenRepository(session).get(token_id)

    def list_for_user(self, user_id: str) -> list[ApiTokenRecord]:
        with self._db.transaction() as session:
            return ApiTokenRepository(session).list_for_user(user_id)

    def touch_last_used(self, token_id: str, now: datetime) -> None:
        with self._db.transaction() as session:
            ApiTokenRepository(session).touch_last_used(token_id, now)

    def revoke(self, token_id: str, now: datetime) -> bool:
        with self._db.transaction() as session:
            return ApiTokenRepository(session).revoke(token_id, now)


class SqlMembershipStore:
    def __init__(self, database: Database, now: Callable[[], datetime]) -> None:
        # A plain function, not the services-layer Clock type: infra must not import services.
        self._db = database
        self._now = now

    def set_role(self, project_id: str, user_id: str, role: Role) -> None:
        with self._db.transaction() as session:
            MembershipRepository(session).set_role(project_id, user_id, role, self._now())

    def role_of(self, project_id: str, user_id: str) -> Role | None:
        with self._db.transaction() as session:
            return MembershipRepository(session).role_of(project_id, user_id)


class SqlRefreshTokenStore:
    """Cloud password sign-in only (PLAN §18.3, §19 Phase 16)."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, token: RefreshTokenRecord) -> None:
        with self._db.transaction() as session:
            RefreshTokenRepository(session).add(token)

    def get_by_hash(self, token_hash: str) -> RefreshTokenRecord | None:
        with self._db.transaction() as session:
            return RefreshTokenRepository(session).get_by_hash(token_hash)

    def revoke(self, token_id: str, now: datetime) -> None:
        with self._db.transaction() as session:
            RefreshTokenRepository(session).revoke(token_id, now)

    def revoke_family(self, family_id: str, now: datetime) -> None:
        with self._db.transaction() as session:
            RefreshTokenRepository(session).revoke_family(family_id, now)


class SqlAuditLogStore:
    """Backs ``AuthService``'s audit writes (PLAN §19 Phase 16 acceptance 3): ``AuthService`` has
    no ``Database`` of its own (it depends only on injected store Protocols), so this is its one
    way to reach the ``audit_logs`` table, the same way every other auth store above reaches its
    own table."""

    def __init__(self, database: Database) -> None:
        self._db = database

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
    ) -> None:
        with self._db.transaction() as session:
            AuditLogRepository(session).append(
                project_id,
                new_audit_log(
                    entry_id,
                    project_id,
                    actor_kind=actor_kind,
                    actor_user_id=actor_user_id,
                    actor_token_id=actor_token_id,
                    action=action,
                    now=now,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    request_id=request_id,
                    ip=ip,
                    user_agent=user_agent,
                ),
            )
