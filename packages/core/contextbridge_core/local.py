"""LocalContextBridge: the in-process implementation of ContextBridgePort (composition root).

It wires settings, clock, database, stores and services together. Adapters construct it once,
call only the port methods, and call ``close()`` when they are done.
"""

from contextbridge_core import __version__
from contextbridge_core.infra.clock import SystemClock
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.stores import SqlLoginLinkStore, SqlMembershipStore, SqlUserStore
from contextbridge_core.infra.ratelimit import InMemoryRateLimiter
from contextbridge_core.infra.security import load_or_create_secret
from contextbridge_core.schema.auth import (
    Actor,
    HealthStatus,
    LoginLinkIssued,
    RequestContext,
    SessionIssued,
    UserInfo,
)
from contextbridge_core.schema.live import ProjectContext, SessionSummary
from contextbridge_core.schema.ops import CommitResult, ContextOp
from contextbridge_core.schema.primitives import SCHEMA_VERSION, AgentKind, SourceKind
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from contextbridge_core.schema.snapshot import VersionMeta
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.context import ContextService
from contextbridge_core.services.interfaces import Clock
from contextbridge_core.settings import CoreSettings


class LocalContextBridge:
    def __init__(self, settings: CoreSettings, *, clock: Clock | None = None) -> None:
        self.settings = settings
        self.clock: Clock = clock or SystemClock()
        if settings.jwt_secret is not None:
            secret = settings.jwt_secret.get_secret_value().encode("utf-8")
        else:
            secret = load_or_create_secret(settings.data_dir)
        self.database = Database.from_settings(settings)
        try:
            # Local mode migrates itself; cloud mode refuses to start on an outdated schema.
            self.database.ensure_schema(auto_upgrade=settings.mode == "local")
        except BaseException:
            self.database.close()
            raise
        self.memberships = SqlMembershipStore(self.database, self.clock.now)
        self._auth = AuthService(
            settings=settings,
            secret=secret,
            users=SqlUserStore(self.database),
            links=SqlLoginLinkStore(self.database),
            memberships=self.memberships,
            # Per process. Enough for one local user; a shared limiter arrives with cloud mode.
            limiter=InMemoryRateLimiter(self.clock),
            clock=self.clock,
        )
        self._context = ContextService(self.database, self._auth, self.clock)

    @property
    def auth(self) -> AuthService:
        return self._auth

    def close(self) -> None:
        """Release database connections."""
        self.database.close()

    def health(self) -> HealthStatus:
        return HealthStatus(
            status="ok", version=__version__, mode=self.settings.mode, schema_version=SCHEMA_VERSION
        )

    def ensure_local_owner(self) -> UserInfo:
        return self._auth.ensure_local_owner()

    def issue_login_link(self) -> LoginLinkIssued:
        return self._auth.issue_login_link()

    def exchange_login_code(self, code: str, ctx: RequestContext) -> SessionIssued:
        return self._auth.exchange_login_code(code, ctx)

    def create_user(self, *, email: str, password: str, display_name: str) -> UserInfo:
        return self._auth.create_user(email=email, password=password, display_name=display_name)

    def login_with_password(self, email: str, password: str, ctx: RequestContext) -> SessionIssued:
        return self._auth.login_with_password(email, password, ctx)

    def authenticate_session(self, token: str) -> Actor:
        return self._auth.authenticate_session(token)

    def get_me(self, actor: Actor) -> UserInfo:
        return self._auth.get_user(actor)

    # ------------------------------------------------------------------ projects and context
    def create_project(self, actor: Actor, request: ProjectCreateRequest) -> ProjectSummary:
        return self._context.create_project(actor, request)

    def get_project(self, actor: Actor, project_id: str) -> ProjectSummary:
        return self._context.get_project(actor, project_id)

    def get_context(self, actor: Actor, project_id: str) -> ProjectContext:
        return self._context.get_context(actor, project_id)

    def commit_context(
        self,
        actor: Actor,
        project_id: str,
        *,
        base_version: int,
        ops: list[ContextOp],
        message: str | None = None,
        source_kind: SourceKind = "manual",
        session_id: str | None = None,
        agent: AgentKind | None = None,
    ) -> CommitResult:
        return self._context.commit(
            actor,
            project_id,
            base_version=base_version,
            ops=ops,
            message=message,
            source_kind=source_kind,
            session_id=session_id,
            agent=agent,
        )

    def list_versions(self, actor: Actor, project_id: str) -> list[VersionMeta]:
        return self._context.list_versions(actor, project_id)

    # ------------------------------------------------------------------ sessions
    def create_session(
        self, actor: Actor, project_id: str, request: SessionCreateRequest
    ) -> SessionSummary:
        return self._context.create_session(actor, project_id, request)

    def update_session(
        self, actor: Actor, project_id: str, session_id: str, request: SessionUpdateRequest
    ) -> SessionSummary:
        return self._context.update_session(actor, project_id, session_id, request)

    def list_sessions(self, actor: Actor, project_id: str) -> list[SessionSummary]:
        return self._context.list_sessions(actor, project_id)


def migrate_database(settings: CoreSettings) -> str:
    """Upgrade the configured database to the newest schema. Returns a line safe to print."""
    database = Database.from_settings(settings)
    try:
        database.upgrade()
        return f"{database.describe()} is at schema revision {database.current_revision()}."
    finally:
        database.close()
