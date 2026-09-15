"""Authentication and authorization use cases (PLAN §18.3-18.4, ADR-010).

Error messages are deliberately generic so they do not reveal whether an account, link or
project exists.
"""

from datetime import datetime, timedelta
from typing import Final, cast

import structlog

from contextbridge_core.domain.auth import (
    ApiTokenRecord,
    LoginLinkRecord,
    RefreshTokenRecord,
    UserRecord,
    after_failed_login,
    after_successful_login,
    is_locked,
    is_refresh_usable,
    is_token_usable,
    password_problem,
)
from contextbridge_core.domain.authz import Action, is_allowed
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.ids import new_id
from contextbridge_core.infra.security import (
    API_TOKEN_PREFIX,
    LOGIN_CODE_PREFIX,
    REFRESH_TOKEN_PREFIX,
    InvalidSessionToken,
    decode_session,
    encode_session,
    hash_password,
    new_api_token,
    new_login_code,
    new_refresh_token,
    new_session_id,
    sha256_hex,
    verify_password,
)
from contextbridge_core.schema.auth import (
    Actor,
    LoginLinkIssued,
    RequestContext,
    SessionIssued,
    TokenPermission,
    UserInfo,
)
from contextbridge_core.schema.tokens import (
    TokenClientKind,
    TokenCreated,
    TokenCreateRequest,
    TokenSummary,
)
from contextbridge_core.services.interfaces import (
    ApiTokenStore,
    AuditWriter,
    Clock,
    LoginLinkStore,
    MembershipReader,
    RateLimiter,
    RefreshTokenStore,
    UserStore,
)
from contextbridge_core.settings import CoreSettings

LOCAL_OWNER_EMAIL: Final = "owner@local.contextbridge.invalid"
AUTH_ATTEMPTS_PER_MINUTE: Final = 5
MAX_CODE_LENGTH: Final = 100

_BAD_LINK = (
    "This sign-in link is invalid, expired, or already used. Restart the server to get a new one."
)
_BAD_PASSWORD = "Email or password is incorrect."
_BAD_SESSION = "Your session has expired or is invalid. Sign in again."
_BAD_TOKEN = "This token is invalid, revoked, or expired."

log = structlog.get_logger("contextbridge.auth")


def to_user_info(user: UserRecord) -> UserInfo:
    return UserInfo(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_local_owner=user.is_local_owner,
    )


def _to_token_summary(record: ApiTokenRecord) -> TokenSummary:
    return TokenSummary(
        id=record.id,
        name=record.name,
        prefix=record.prefix,
        client_kind=cast(TokenClientKind, record.client_kind),
        scope_project_id=record.scope_project_id,
        permission=cast(TokenPermission, record.permission),
        expires_at=record.expires_at,
        last_used_at=record.last_used_at,
        revoked_at=record.revoked_at,
        created_at=record.created_at,
    )


class AuthService:
    def __init__(
        self,
        *,
        settings: CoreSettings,
        secret: bytes,
        users: UserStore,
        links: LoginLinkStore,
        memberships: MembershipReader,
        limiter: RateLimiter,
        clock: Clock,
        tokens: ApiTokenStore,
        refresh_tokens: RefreshTokenStore,
        audit: AuditWriter,
    ) -> None:
        self._settings = settings
        self._secret = secret
        self._users = users
        self._links = links
        self._memberships = memberships
        self._limiter = limiter
        self._clock = clock
        self._tokens = tokens
        self._refresh_tokens = refresh_tokens
        self._audit = audit

    # ------------------------------------------------------------------ users
    def ensure_local_owner(self) -> UserInfo:
        if self._settings.mode != "local":
            raise ContextBridgeError(
                ErrorCode.PERMISSION_DENIED, "Local sign-in is disabled in cloud mode."
            )
        existing = self._users.get_local_owner()
        if existing is not None:
            return to_user_info(existing)
        now = self._clock.now()
        owner = UserRecord(
            id=new_id("usr"),
            email=LOCAL_OWNER_EMAIL,
            display_name="Local owner",
            password_hash=None,
            is_local_owner=True,
            is_active=True,
            failed_login_count=0,
            locked_until=None,
            created_at=now,
            updated_at=now,
        )
        try:
            self._users.add(owner)
        except ValueError:
            # Another process (the CLI or MCP server) created the owner first. The database
            # allows only one, so use that one.
            winner = self._users.get_local_owner()
            if winner is None:
                raise
            return to_user_info(winner)
        log.info("auth.local_owner_created", user_id=owner.id)
        return to_user_info(owner)

    def create_user(self, *, email: str, password: str, display_name: str) -> UserInfo:
        problem = password_problem(password)
        if problem is not None:
            raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, problem)
        now = self._clock.now()
        info = UserInfo(
            id=new_id("usr"), email=email, display_name=display_name, is_local_owner=False
        )
        if self._users.get_by_email(info.email) is not None:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR, "A user with this email already exists."
            )
        self._users.add(
            UserRecord(
                id=info.id,
                email=info.email,
                display_name=info.display_name,
                password_hash=hash_password(password),
                is_local_owner=False,
                is_active=True,
                failed_login_count=0,
                locked_until=None,
                created_at=now,
                updated_at=now,
            )
        )
        self._audit.record(
            new_id("aud"),
            None,
            actor_kind="user",
            actor_user_id=info.id,
            actor_token_id=None,
            action="auth.user_registered",
            now=now,
            entity_type="user",
            entity_id=info.id,
        )
        log.info("auth.user_created", user_id=info.id)
        return info

    # ------------------------------------------------------------------ local sign-in links
    def issue_login_link(self) -> LoginLinkIssued:
        owner = self.ensure_local_owner()
        now = self._clock.now()
        code = new_login_code()
        expires_at = now + timedelta(minutes=self._settings.login_link_ttl_minutes)
        self._links.add(
            LoginLinkRecord(
                id=new_id("lnk"),
                user_id=owner.id,
                code_hash=sha256_hex(code),
                expires_at=expires_at,
                used_at=None,
                created_at=now,
            )
        )
        log.info("auth.login_link_issued", user_id=owner.id, expires_at=expires_at.isoformat())
        return LoginLinkIssued(code=code, expires_at=expires_at)

    def exchange_login_code(self, code: str, ctx: RequestContext) -> SessionIssued:
        self._rate_limit("exchange", ctx)
        if not code.startswith(LOGIN_CODE_PREFIX) or len(code) > MAX_CODE_LENGTH:
            log.warning("auth.login_link_rejected", reason="malformed", request_id=ctx.request_id)
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_LINK)
        link = self._links.consume(sha256_hex(code), self._clock.now())
        user = self._users.get(link.user_id) if link is not None else None
        if link is None or user is None or not user.is_active:
            log.warning(
                "auth.login_link_rejected",
                reason="unknown_used_or_expired",
                request_id=ctx.request_id,
            )
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_LINK)
        log.info(
            "auth.login_succeeded", method="login_link", user_id=user.id, request_id=ctx.request_id
        )
        now = self._clock.now()
        self._audit.record(
            new_id("aud"),
            None,
            actor_kind="user",
            actor_user_id=user.id,
            actor_token_id=None,
            action="auth.login_succeeded",
            now=now,
            entity_type="user",
            entity_id=user.id,
            request_id=ctx.request_id,
            ip=ctx.client_ip,
            user_agent=ctx.user_agent,
        )
        return self._issue_session(user, now=now)

    # ------------------------------------------------------------------ password sign-in
    def login_with_password(self, email: str, password: str, ctx: RequestContext) -> SessionIssued:
        self._rate_limit("login", ctx)
        now = self._clock.now()
        user = self._users.get_by_email(email.strip().lower())
        if user is not None and is_locked(user, now):
            assert user.locked_until is not None
            wait = max(1, int((user.locked_until - now).total_seconds()))
            log.warning(
                "auth.login_failed", reason="locked", user_id=user.id, request_id=ctx.request_id
            )
            self._audit_login_failed(user.id, now, ctx)
            raise ContextBridgeError(
                ErrorCode.ACCOUNT_LOCKED,
                "Too many failed sign-in attempts. Try again later.",
                retry_after_seconds=wait,
            )
        valid = (
            user is not None
            and user.is_active
            and user.password_hash is not None
            and verify_password(user.password_hash, password)
        )
        if user is None or not valid:
            if user is not None:
                self._users.save(after_failed_login(user, now))
            log.warning("auth.login_failed", reason="bad_credentials", request_id=ctx.request_id)
            self._audit_login_failed(user.id if user is not None else None, now, ctx)
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_PASSWORD)
        user = after_successful_login(user, now)
        self._users.save(user)
        log.info(
            "auth.login_succeeded", method="password", user_id=user.id, request_id=ctx.request_id
        )
        self._audit.record(
            new_id("aud"),
            None,
            actor_kind="user",
            actor_user_id=user.id,
            actor_token_id=None,
            action="auth.login_succeeded",
            now=now,
            entity_type="user",
            entity_id=user.id,
            request_id=ctx.request_id,
            ip=ctx.client_ip,
            user_agent=ctx.user_agent,
        )
        if self._settings.mode != "cloud":
            return self._issue_session(user)
        family_id = new_id("rft")
        return self._issue_session_with_refresh(user, family_id, now)

    def _audit_login_failed(self, user_id: str | None, now: datetime, ctx: RequestContext) -> None:
        self._audit.record(
            new_id("aud"),
            None,
            actor_kind="user" if user_id is not None else "system",
            actor_user_id=user_id,
            actor_token_id=None,
            action="auth.login_failed",
            now=now,
            entity_type="user",
            entity_id=user_id,
            request_id=ctx.request_id,
            ip=ctx.client_ip,
            user_agent=ctx.user_agent,
        )

    # ------------------------------------------------------------------ sessions
    def authenticate_session(self, token: str) -> Actor:
        try:
            claims = decode_session(self._secret, token, now=self._clock.now())
        except InvalidSessionToken as exc:
            log.info("auth.session_rejected", reason=str(exc))
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION) from exc
        user = self._users.get(str(claims["sub"]))
        if user is None or not user.is_active:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        return Actor(kind="user", user_id=user.id, session_id=str(claims["sid"]))

    def get_user(self, actor: Actor) -> UserInfo:
        user = self._users.get(actor.user_id) if actor.user_id else None
        if user is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        return to_user_info(user)

    # ------------------------------------------------------------------ API tokens (PLAN §15.4)
    def create_token(self, actor: Actor, request: TokenCreateRequest) -> TokenCreated:
        if actor.user_id is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")
        if request.scope_project_id is not None:
            role = self._memberships.role_of(request.scope_project_id, actor.user_id)
            if role is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
        now = self._clock.now()
        expires_at = (
            now + timedelta(days=request.expires_in_days)
            if request.expires_in_days is not None
            else None
        )
        raw = new_api_token()
        record = ApiTokenRecord(
            id=new_id("tok"),
            user_id=actor.user_id,
            name=request.name,
            prefix=raw[: len(API_TOKEN_PREFIX) + 8],
            token_hash=sha256_hex(raw),
            client_kind=request.client_kind,
            scope_project_id=request.scope_project_id,
            permission=request.permission,
            expires_at=expires_at,
            last_used_at=None,
            revoked_at=None,
            created_at=now,
        )
        self._tokens.add(record)
        log.info(
            "auth.token_created",
            user_id=actor.user_id,
            token_id=record.id,
            client_kind=request.client_kind,
            scope_project_id=request.scope_project_id,
        )
        self._audit.record(
            new_id("aud"),
            request.scope_project_id,
            actor_kind=actor.kind,
            actor_user_id=actor.user_id,
            actor_token_id=actor.token_id,
            action="auth.token_created",
            now=now,
            entity_type="token",
            entity_id=record.id,
        )
        return TokenCreated(token=raw, summary=_to_token_summary(record))

    def list_tokens(self, actor: Actor) -> list[TokenSummary]:
        if actor.user_id is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")
        return [_to_token_summary(record) for record in self._tokens.list_for_user(actor.user_id)]

    def revoke_token(self, actor: Actor, token_id: str) -> None:
        if actor.user_id is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")
        record = self._tokens.get(token_id)
        if record is None or record.user_id != actor.user_id:
            raise ContextBridgeError(ErrorCode.NOT_FOUND, "Token not found.")
        now = self._clock.now()
        self._tokens.revoke(token_id, now)
        log.info("auth.token_revoked", user_id=actor.user_id, token_id=token_id)
        self._audit.record(
            new_id("aud"),
            record.scope_project_id,
            actor_kind=actor.kind,
            actor_user_id=actor.user_id,
            actor_token_id=actor.token_id,
            action="auth.token_revoked",
            now=now,
            entity_type="token",
            entity_id=token_id,
        )

    def authenticate_token(self, token: str) -> Actor:
        """Resolve a bearer/CLI/MCP token to an ``Actor`` (PLAN §15.4's "Actor" row): hash lookup,
        then not-revoked-or-expired, then the owning user is still active. Scope and membership
        are re-checked per call by ``authorize`` — this method only proves who is asking."""
        if not token.startswith(API_TOKEN_PREFIX) or len(token) > MAX_CODE_LENGTH:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_TOKEN)
        record = self._tokens.get_by_hash(sha256_hex(token))
        now = self._clock.now()
        if record is None or not is_token_usable(record, now):
            log.info("auth.token_rejected", reason="unknown_revoked_or_expired")
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_TOKEN)
        user = self._users.get(record.user_id)
        if user is None or not user.is_active:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_TOKEN)
        self._tokens.touch_last_used(record.id, now)
        return Actor(
            kind="token",
            user_id=user.id,
            token_id=record.id,
            scope_project_id=record.scope_project_id,
            token_permission=cast(TokenPermission, record.permission),
        )

    # ------------------------------------------------------------------ authorization
    def authorize(self, actor: Actor, project_id: str, action: Action) -> None:
        """Raise NOT_FOUND for projects the actor cannot see, PERMISSION_DENIED otherwise."""
        visible = actor.scope_project_id in (None, project_id)
        role = self._memberships.role_of(project_id, actor.user_id) if actor.user_id else None
        if not visible or role is None:
            log.warning(
                "authz.denied", project_id=project_id, action=action.value, reason="not_visible"
            )
            self._audit_denied(actor, project_id, action)
            raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
        if not is_allowed(role, action, actor.token_permission):
            log.warning(
                "authz.denied", project_id=project_id, action=action.value, reason="insufficient"
            )
            self._audit_denied(actor, project_id, action)
            raise ContextBridgeError(
                ErrorCode.PERMISSION_DENIED,
                f"Your access to this project does not allow the '{action.value}' action.",
            )

    def _audit_denied(self, actor: Actor, project_id: str, action: Action) -> None:
        """PLAN §18.4: "Every denial is written to the audit log as authz.denied."

        The ``audit_logs.project_id`` column is a real foreign key, but this fires precisely when
        ``project_id`` might not exist (the "not visible" branch covers both "no such project"
        and "exists, but you may not see it" on purpose, so a caller cannot tell them apart) — so
        the attempted id goes in ``entity_id`` (a plain column, no FK) instead, never in the FK
        column itself.
        """
        self._audit.record(
            new_id("aud"),
            None,
            actor_kind=actor.kind,
            actor_user_id=actor.user_id,
            actor_token_id=actor.token_id,
            action="authz.denied",
            now=self._clock.now(),
            entity_type="project",
            entity_id=project_id,
        )

    # ------------------------------------------------------------------ refresh tokens (PLAN
    # §18.3 cloud mode, §19 Phase 16 acceptance 2)
    def refresh_session(self, refresh_token: str, ctx: RequestContext) -> SessionIssued:
        """Rotate a refresh token: the presented token is revoked and a new access token plus a
        new refresh token (same family) are issued. Presenting a token that is already revoked —
        because it was already rotated, or because it was stolen and the thief is replaying it —
        cannot be told apart, so *any* reuse revokes the whole family (acceptance 2), forcing a
        fresh sign-in."""
        self._rate_limit("refresh", ctx)
        malformed = not refresh_token.startswith(REFRESH_TOKEN_PREFIX) or (
            len(refresh_token) > MAX_CODE_LENGTH
        )
        if malformed:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        now = self._clock.now()
        record = self._refresh_tokens.get_by_hash(sha256_hex(refresh_token))
        if record is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        if record.revoked_at is not None:
            log.warning(
                "auth.refresh_reuse_detected", user_id=record.user_id, family_id=record.family_id
            )
            self._refresh_tokens.revoke_family(record.family_id, now)
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        if not is_refresh_usable(record, now):
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        user = self._users.get(record.user_id)
        if user is None or not user.is_active:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, _BAD_SESSION)
        self._refresh_tokens.revoke(record.id, now)
        log.info("auth.session_refreshed", user_id=user.id, family_id=record.family_id)
        return self._issue_session_with_refresh(user, record.family_id, now)

    def logout(self, refresh_token: str | None) -> None:
        """Best-effort: revokes the refresh token family so the tab that just signed out cannot
        be silently resumed by replaying a refresh token captured earlier. Unknown or malformed
        tokens are ignored rather than reported, the same as every other auth failure here."""
        if refresh_token is None or not refresh_token.startswith(REFRESH_TOKEN_PREFIX):
            return
        record = self._refresh_tokens.get_by_hash(sha256_hex(refresh_token))
        if record is not None:
            self._refresh_tokens.revoke_family(record.family_id, self._clock.now())

    def _issue_session_with_refresh(
        self, user: UserRecord, family_id: str, now: datetime
    ) -> SessionIssued:
        refresh_expires_at = now + timedelta(days=self._settings.refresh_ttl_days)
        raw_refresh = new_refresh_token()
        self._refresh_tokens.add(
            RefreshTokenRecord(
                id=new_id("rft"),
                user_id=user.id,
                family_id=family_id,
                token_hash=sha256_hex(raw_refresh),
                expires_at=refresh_expires_at,
                revoked_at=None,
                created_at=now,
            )
        )
        session = self._issue_session(user, now=now, ttl_minutes=self._settings.access_ttl_minutes)
        return session.model_copy(
            update={"refresh_token": raw_refresh, "refresh_expires_at": refresh_expires_at}
        )

    # ------------------------------------------------------------------ helpers
    def _issue_session(
        self, user: UserRecord, *, now: datetime | None = None, ttl_minutes: int | None = None
    ) -> SessionIssued:
        now = now or self._clock.now()
        expires_at = now + timedelta(minutes=ttl_minutes or self._settings.session_ttl_minutes)
        token = encode_session(
            self._secret,
            user_id=user.id,
            session_id=new_session_id(),
            issued_at=now,
            expires_at=expires_at,
        )
        return SessionIssued(token=token, expires_at=expires_at, user=to_user_info(user))

    def _rate_limit(self, operation: str, ctx: RequestContext) -> None:
        decision = self._limiter.hit(
            f"auth:{operation}:{ctx.client_ip or 'unknown'}",
            limit=AUTH_ATTEMPTS_PER_MINUTE,
            window=timedelta(minutes=1),
        )
        if not decision.allowed:
            log.warning("auth.rate_limited", operation=operation, request_id=ctx.request_id)
            raise ContextBridgeError(
                ErrorCode.RATE_LIMITED,
                f"Too many sign-in attempts. Try again in {decision.retry_after_seconds} s.",
                retry_after_seconds=decision.retry_after_seconds,
            )
