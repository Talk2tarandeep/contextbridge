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
