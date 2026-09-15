"""ContextBridgePort: the only interface adapters use (ADR-001).

REST, MCP and CLI call these methods and nothing else in the core. Methods grow phase by phase;
Phase 3 covers health and authentication.
"""

from typing import Literal, Protocol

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
    GitStateSummary,
    ProjectContext,
    QualityReport,
    SessionSummary,
)
from contextbridge_core.schema.mcp import AgentUpdateRequest, AgentUpdateResult
from contextbridge_core.schema.ops import CommitResult, ContextOp
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.primitives import AgentKind, HandoffTarget, SourceKind
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from contextbridge_core.schema.snapshot import ContextSnapshot, VersionMeta
from contextbridge_core.schema.tokens import TokenCreated, TokenCreateRequest, TokenSummary


class ContextBridgePort(Protocol):
    def health(self) -> HealthStatus: ...

    # Local sign-in. issue_login_link is called only by the local server process at startup.
    def ensure_local_owner(self) -> UserInfo: ...
    def issue_login_link(self) -> LoginLinkIssued: ...
    def exchange_login_code(self, code: str, ctx: RequestContext) -> SessionIssued: ...

    # Password sign-in (cloud path). Registration arrives in Phase 16.
    def create_user(self, *, email: str, password: str, display_name: str) -> UserInfo: ...
    def login_with_password(
        self, email: str, password: str, ctx: RequestContext
    ) -> SessionIssued: ...

    # Sessions
    def authenticate_session(self, token: str) -> Actor: ...
    def get_me(self, actor: Actor) -> UserInfo: ...

    # API tokens (PLAN §15.4, §16.2)
    def create_token(self, actor: Actor, request: TokenCreateRequest) -> TokenCreated: ...
    def list_tokens(self, actor: Actor) -> list[TokenSummary]: ...
    def revoke_token(self, actor: Actor, token_id: str) -> None: ...
    def authenticate_token(self, token: str) -> Actor: ...

    # Projects and the context engine (PLAN §10, §14.1)
    def create_project(self, actor: Actor, request: ProjectCreateRequest) -> ProjectSummary: ...
    def get_project(self, actor: Actor, project_id: str) -> ProjectSummary: ...
    def list_projects(self, actor: Actor) -> list[ProjectSummary]: ...
    def resolve_project_by_slug(self, slug: str) -> str | None: ...
    def set_mcp_auto_apply(
        self, actor: Actor, project_id: str, enabled: bool
    ) -> ProjectSummary: ...
    def get_context(self, actor: Actor, project_id: str) -> ProjectContext: ...
    def get_quality(self, actor: Actor, project_id: str) -> QualityReport: ...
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
    ) -> CommitResult: ...
    def list_versions(self, actor: Actor, project_id: str) -> list[VersionMeta]: ...
    def get_version(self, actor: Actor, project_id: str, number: int) -> ContextSnapshot: ...
    def diff_versions(
        self, actor: Actor, project_id: str, from_number: int, to_number: int
    ) -> ContextDiff: ...
    def restore(self, actor: Actor, project_id: str, version_number: int) -> CommitResult: ...
    def changes_since(self, actor: Actor, project_id: str, since_version: int) -> ChangesSince: ...

    # Agent sessions
    def create_session(
        self, actor: Actor, project_id: str, request: SessionCreateRequest
    ) -> SessionSummary: ...
    def update_session(
        self, actor: Actor, project_id: str, session_id: str, request: SessionUpdateRequest
    ) -> SessionSummary: ...
    def list_sessions(self, actor: Actor, project_id: str) -> list[SessionSummary]: ...

    # Imports and proposals (PLAN §9, §14.1)
    def start_import(
        self, actor: Actor, project_id: str, request: ImportCreateRequest
    ) -> ImportStartResult: ...
    def run_import_job(self, import_id: str, job_id: str, raw_text: str) -> None: ...
    def get_import(self, actor: Actor, project_id: str, import_id: str) -> ImportView: ...
    def list_imports(self, actor: Actor, project_id: str) -> list[ImportView]: ...
    def get_job(self, actor: Actor, job_id: str) -> JobView: ...
    def get_proposal(self, actor: Actor, project_id: str, proposal_id: str) -> ProposalView: ...
    def apply_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: ApplyProposalRequest
    ) -> ApplyResult: ...
    def reject_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: RejectProposalRequest
    ) -> None: ...
    def update_context_from_agent(
        self, actor: Actor, project_id: str, request: AgentUpdateRequest
    ) -> AgentUpdateResult: ...
    def apply_auto_changes(
        self, actor: Actor, project_id: str, proposal_id: str
    ) -> AgentUpdateResult: ...

    # Handoffs and export (PLAN §12, §14.1)
    def render_context(
        self, actor: Actor, project_id: str, *, target: HandoffTarget, budget_tokens: int | None
    ) -> ContextPreview: ...
    def validate_handoff(
        self, actor: Actor, project_id: str, request: HandoffValidateRequest
    ) -> ValidationResult: ...
    def create_handoff(
        self, actor: Actor, project_id: str, request: HandoffCreateRequest
    ) -> HandoffDetail: ...
    def get_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> HandoffDetail: ...
    def list_handoffs(self, actor: Actor, project_id: str) -> list[HandoffSummary]: ...
    def publish_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> ProjectSummary: ...
    def unpublish_handoff(self, actor: Actor, project_id: str) -> ProjectSummary: ...
    def download_handoff(
        self,
        actor: Actor,
        project_id: str,
        handoff_id: str,
        target_format: Literal["json", "markdown"],
    ) -> tuple[str, str]: ...
    def export(self, actor: Actor, project_id: str) -> ContextPackage: ...

    # Git verification (PLAN §11, §14.1)
    def get_git_state(self, actor: Actor, project_id: str) -> GitStateSummary | None: ...
    def sync_git(self, actor: Actor, project_id: str) -> GitStateSummary: ...

    # Conflicts (PLAN §9.9, §14.1)
    def list_conflicts(
        self, actor: Actor, project_id: str, status: str | None
    ) -> list[ConflictView]: ...
    def resolve_conflict(
        self, actor: Actor, project_id: str, conflict_id: str, request: ResolveConflictRequest
    ) -> ConflictView: ...
