"""LocalContextBridge: the in-process implementation of ContextBridgePort (composition root).

It wires settings, clock, database, stores and services together. Adapters construct it once,
call only the port methods, and call ``close()`` when they are done.
"""

from typing import Literal

from contextbridge_core import __version__
from contextbridge_core.infra.clock import SystemClock
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.stores import (
    SqlApiTokenStore,
    SqlAuditLogStore,
    SqlLoginLinkStore,
    SqlMembershipStore,
    SqlRefreshTokenStore,
    SqlUserStore,
)
from contextbridge_core.infra.events import NullEventPublisher
from contextbridge_core.infra.git import GitRunner
from contextbridge_core.infra.ratelimit import InMemoryRateLimiter
from contextbridge_core.infra.security import load_or_create_secret
from contextbridge_core.schema.audit import AuditEntry
from contextbridge_core.schema.auth import (
    Actor,
    HealthStatus,
    LoginLinkIssued,
    RequestContext,
    SessionIssued,
    UserInfo,
)
from contextbridge_core.schema.conflicts import ConflictView, ResolveConflictRequest
from contextbridge_core.schema.diff import ChangesSince, ContextDiff
from contextbridge_core.schema.handoff import (
    ContextPreview,
    HandoffCreateRequest,
    HandoffDetail,
    HandoffSummary,
    HandoffValidateRequest,
    ValidationResult,
)
from contextbridge_core.schema.imports import (
    ApplyProposalRequest,
    ApplyResult,
    ImportCreateRequest,
    ImportStartResult,
    ImportView,
    JobView,
    ProposalView,
    RejectProposalRequest,
)
from contextbridge_core.schema.live import (
    GitSnapshotUpload,
    GitStateSummary,
    ProjectContext,
    QualityReport,
    SessionSummary,
)
from contextbridge_core.schema.mcp import AgentUpdateRequest, AgentUpdateResult
from contextbridge_core.schema.ops import CommitResult, ContextOp
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.primitives import (
    SCHEMA_VERSION,
    AgentKind,
    HandoffTarget,
    SourceKind,
)
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from contextbridge_core.schema.snapshot import ContextSnapshot, VersionMeta
from contextbridge_core.schema.tokens import TokenCreated, TokenCreateRequest, TokenSummary
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.conflicts import ConflictService
from contextbridge_core.services.context import ContextService
from contextbridge_core.services.git import GitService
from contextbridge_core.services.handoff import HandoffService
from contextbridge_core.services.imports import ImportService, mark_interrupted_jobs
from contextbridge_core.services.interfaces import Clock, EventPublisher
from contextbridge_core.settings import CoreSettings


class LocalContextBridge:
    def __init__(
        self,
        settings: CoreSettings,
        *,
        clock: Clock | None = None,
        events: EventPublisher | None = None,
    ) -> None:
        self.settings = settings
        self.clock: Clock = clock or SystemClock()
        self.events: EventPublisher = events or NullEventPublisher()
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
            tokens=SqlApiTokenStore(self.database),
            refresh_tokens=SqlRefreshTokenStore(self.database),
            audit=SqlAuditLogStore(self.database),
        )
        self._context = ContextService(self.database, self._auth, self.clock, self.events)
        self._git = GitService(
            self.database,
            self._auth,
            self.clock,
            runner=GitRunner(),
            # Per process, like the auth limiter above: one local user, so one process-wide window
            # per project is exactly the PLAN §11.2 "one sync per 10s per project" rule.
            limiter=InMemoryRateLimiter(self.clock),
            events=self.events,
            mode=settings.mode,
        )
        self._imports = ImportService(
            self.database,
            self._context,
            self._auth,
            self.clock,
            anthropic_api_key=(
                settings.anthropic_api_key.get_secret_value()
                if settings.anthropic_api_key
                else None
            ),
            anthropic_model=settings.anthropic_model,
            openai_compatible_api_key=(
                settings.openai_compatible_api_key.get_secret_value()
                if settings.openai_compatible_api_key
                else None
            ),
            openai_compatible_base_url=settings.openai_compatible_base_url,
            openai_compatible_model=settings.openai_compatible_model,
            # Per process, like the auth limiter above: one MCP server process per project, so a
            # process-wide window is exactly the PLAN §15.4 "per token" rule in practice.
            limiter=InMemoryRateLimiter(self.clock),
            events=self.events,
        )
        self._handoffs = HandoffService(self.database, self._context, self._auth, self.clock)
        self._conflicts = ConflictService(self.database, self._context, self._auth, self.clock)
        # PLAN §4.7: a job left "running" belonged to a process that no longer exists.
        mark_interrupted_jobs(self.database, self.clock.now())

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

    def refresh_session(self, refresh_token: str, ctx: RequestContext) -> SessionIssued:
        return self._auth.refresh_session(refresh_token, ctx)

    def logout(self, refresh_token: str | None) -> None:
        self._auth.logout(refresh_token)

    def authenticate_session(self, token: str) -> Actor:
        return self._auth.authenticate_session(token)

    def get_me(self, actor: Actor) -> UserInfo:
        return self._auth.get_user(actor)

    # ------------------------------------------------------------------ API tokens
    def create_token(self, actor: Actor, request: TokenCreateRequest) -> TokenCreated:
        return self._auth.create_token(actor, request)

    def list_tokens(self, actor: Actor) -> list[TokenSummary]:
        return self._auth.list_tokens(actor)

    def revoke_token(self, actor: Actor, token_id: str) -> None:
        self._auth.revoke_token(actor, token_id)

    def authenticate_token(self, token: str) -> Actor:
        return self._auth.authenticate_token(token)

    # ------------------------------------------------------------------ projects and context
    def create_project(self, actor: Actor, request: ProjectCreateRequest) -> ProjectSummary:
        return self._context.create_project(actor, request)

    def get_project(self, actor: Actor, project_id: str) -> ProjectSummary:
        return self._context.get_project(actor, project_id)

    def list_projects(self, actor: Actor) -> list[ProjectSummary]:
        return self._context.list_projects(actor)

    def resolve_project_by_slug(self, slug: str) -> str | None:
        return self._context.resolve_project_by_slug(slug)

    def set_mcp_auto_apply(self, actor: Actor, project_id: str, enabled: bool) -> ProjectSummary:
        return self._context.set_mcp_auto_apply(actor, project_id, enabled)

    def delete_project(self, actor: Actor, project_id: str) -> None:
        self._context.delete_project(actor, project_id)

    def list_audit_log(self, actor: Actor, project_id: str) -> list[AuditEntry]:
        return self._context.list_audit_log(actor, project_id)

    def get_context(self, actor: Actor, project_id: str) -> ProjectContext:
        return self._context.get_context(actor, project_id)

    def get_quality(self, actor: Actor, project_id: str) -> QualityReport:
        return self._context.get_quality(actor, project_id)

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

    def get_version(self, actor: Actor, project_id: str, number: int) -> ContextSnapshot:
        return self._context.get_version(actor, project_id, number)

    def diff_versions(
        self, actor: Actor, project_id: str, from_number: int, to_number: int
    ) -> ContextDiff:
        return self._context.diff_versions(actor, project_id, from_number, to_number)

    def restore(self, actor: Actor, project_id: str, version_number: int) -> CommitResult:
        return self._context.restore(actor, project_id, version_number)

    def changes_since(self, actor: Actor, project_id: str, since_version: int) -> ChangesSince:
        return self._context.changes_since(actor, project_id, since_version)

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

    # ------------------------------------------------------------------ imports and proposals
    def start_import(
        self, actor: Actor, project_id: str, request: ImportCreateRequest
    ) -> ImportStartResult:
        return self._imports.start_import(actor, project_id, request)

    def run_import_job(self, import_id: str, job_id: str, raw_text: str) -> None:
        """Runs the ingestion pipeline. Called from a background task (web) or synchronously right
        after ``start_import`` (CLI); never authenticated by a user request of its own."""
        self._imports.run_import_job(import_id, job_id, raw_text)

    def get_import(self, actor: Actor, project_id: str, import_id: str) -> ImportView:
        return self._imports.get_import(actor, project_id, import_id)

    def list_imports(self, actor: Actor, project_id: str) -> list[ImportView]:
        return self._imports.list_imports(actor, project_id)

    def get_job(self, actor: Actor, job_id: str) -> JobView:
        return self._imports.get_job(actor, job_id)

    def get_proposal(self, actor: Actor, project_id: str, proposal_id: str) -> ProposalView:
        return self._imports.get_proposal(actor, project_id, proposal_id)

    def apply_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: ApplyProposalRequest
    ) -> ApplyResult:
        return self._imports.apply_proposal(actor, project_id, proposal_id, request)

    def reject_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: RejectProposalRequest
    ) -> None:
        self._imports.reject_proposal(actor, project_id, proposal_id, request)

    def update_context_from_agent(
        self, actor: Actor, project_id: str, request: AgentUpdateRequest
    ) -> AgentUpdateResult:
        return self._imports.update_context_from_agent(actor, project_id, request)

    def apply_auto_changes(
        self, actor: Actor, project_id: str, proposal_id: str
    ) -> AgentUpdateResult:
        return self._imports.apply_auto_changes(actor, project_id, proposal_id)

    def import_package(self, actor: Actor, project_id: str, raw_package: str) -> ProposalView:
        return self._imports.import_package(actor, project_id, raw_package)

    # ------------------------------------------------------------------ handoffs and export
    def render_context(
        self, actor: Actor, project_id: str, *, target: HandoffTarget, budget_tokens: int | None
    ) -> ContextPreview:
        return self._handoffs.render_context(
            actor, project_id, target=target, budget_tokens=budget_tokens
        )

    def validate_handoff(
        self, actor: Actor, project_id: str, request: HandoffValidateRequest
    ) -> ValidationResult:
        return self._handoffs.validate_handoff(actor, project_id, request)

    def create_handoff(
        self, actor: Actor, project_id: str, request: HandoffCreateRequest
    ) -> HandoffDetail:
        return self._handoffs.create_handoff(actor, project_id, request)

    def get_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> HandoffDetail:
        return self._handoffs.get_handoff(actor, project_id, handoff_id)

    def list_handoffs(self, actor: Actor, project_id: str) -> list[HandoffSummary]:
        return self._handoffs.list_handoffs(actor, project_id)

    def publish_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> ProjectSummary:
        return self._handoffs.publish_handoff(actor, project_id, handoff_id)

    def unpublish_handoff(self, actor: Actor, project_id: str) -> ProjectSummary:
        return self._handoffs.unpublish_handoff(actor, project_id)

    def download_handoff(
        self,
        actor: Actor,
        project_id: str,
        handoff_id: str,
        target_format: Literal["json", "markdown"],
    ) -> tuple[str, str]:
        return self._handoffs.download_handoff(actor, project_id, handoff_id, target_format)

    def export(self, actor: Actor, project_id: str) -> ContextPackage:
        return self._handoffs.export(actor, project_id)

    # ------------------------------------------------------------------ git verification
    def get_git_state(self, actor: Actor, project_id: str) -> GitStateSummary | None:
        return self._git.get_git_state(actor, project_id)

    def sync_git(self, actor: Actor, project_id: str) -> GitStateSummary:
        return self._git.sync(actor, project_id)

    def record_git_snapshot(
        self, actor: Actor, project_id: str, snapshot: GitSnapshotUpload
    ) -> GitStateSummary:
        return self._git.record_snapshot(actor, project_id, snapshot)

    # ------------------------------------------------------------------ conflicts
    def list_conflicts(
        self, actor: Actor, project_id: str, status: str | None
    ) -> list[ConflictView]:
        return self._conflicts.list_conflicts(actor, project_id, status)

    def resolve_conflict(
        self, actor: Actor, project_id: str, conflict_id: str, request: ResolveConflictRequest
    ) -> ConflictView:
        return self._conflicts.resolve_conflict(actor, project_id, conflict_id, request)


def migrate_database(settings: CoreSettings) -> str:
    """Upgrade the configured database to the newest schema. Returns a line safe to print."""
    database = Database.from_settings(settings)
    try:
        database.upgrade()
        return f"{database.describe()} is at schema revision {database.current_revision()}."
    finally:
        database.close()
