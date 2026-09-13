"""ContextBridgePort: the only interface adapters use (ADR-001).

REST, MCP and CLI call these methods and nothing else in the core. Methods grow phase by phase;
Phase 3 covers health and authentication.
"""

from typing import Protocol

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
from contextbridge_core.schema.primitives import AgentKind, SourceKind
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from contextbridge_core.schema.snapshot import VersionMeta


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

    # Projects and the context engine (PLAN §10, §14.1)
    def create_project(self, actor: Actor, request: ProjectCreateRequest) -> ProjectSummary: ...
    def get_project(self, actor: Actor, project_id: str) -> ProjectSummary: ...
    def get_context(self, actor: Actor, project_id: str) -> ProjectContext: ...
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

    # Agent sessions
    def create_session(
        self, actor: Actor, project_id: str, request: SessionCreateRequest
    ) -> SessionSummary: ...
    def update_session(
        self, actor: Actor, project_id: str, session_id: str, request: SessionUpdateRequest
    ) -> SessionSummary: ...
    def list_sessions(self, actor: Actor, project_id: str) -> list[SessionSummary]: ...
