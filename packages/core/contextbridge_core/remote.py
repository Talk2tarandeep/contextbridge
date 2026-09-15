"""``RemoteContextBridge``: the CLI and MCP server's ``ContextBridgePort`` implementation in cloud
mode (PLAN §19 Phase 19, §4.3). Transport only — every method serializes its arguments, calls the
matching REST route with a project-scoped API token as a bearer credential, and parses the
response back into the same DTOs ``LocalContextBridge`` returns. The two implementations share one
contract test suite (``tests/contract/``); a real behavioral difference between them there is a
test failure, not a documented limit.

**Authentication.** A bearer API token (``cbt_...``, the same kind ``AuthService.create_token``
already mints for MCP in local mode), not a browser session. The token is a long-lived,
project-scoped credential a human mints once from the signed-in web UI (``POST /auth/tokens``)
and then hands to ``cb``/the MCP server — the same bootstrap story local mode already has for MCP.
Because of that, every session-cookie-shaped method on ``ContextBridgePort`` (local sign-in links,
password login/registration/refresh/logout, and the two low-level token-validation methods the
REST layer calls internally) has no meaningful remote equivalent and raises a clear error instead
of silently doing nothing — PLAN's own "be honest about limits" rule (S10), not an oversight.

**MCP's cloud transport does not use this class.** PLAN §15's own diagram routes cloud MCP traffic
through Streamable HTTP straight into the API server's own in-process ``LocalContextBridge``
(``/mcp`` mounted alongside the REST routes, PLAN §19 Phase 19) — the same way REST routes already
work — not through a second network hop via this HTTP client. ``update_context_from_agent`` and
``apply_auto_changes`` (MCP-only port methods, never called by the CLI) therefore have no REST
route to call and are two more "not supported here" stubs.

**Git is the one place the *implementation*, not just the transport, genuinely differs.**
``sync_git`` here does not call `POST .../git/sync` (that would ask the server to run `git` on a
`repo_path` that names a path on someone else's machine) — it runs `git` locally via
``git_snapshot.collect_snapshot`` and uploads the result to `POST .../git/snapshots`, matching
PLAN §11.2 and R3 exactly. The *port signature* stays identical between Local and Remote, which is
what lets adapter code (``cb git sync``, ``GitService`` itself) stay mode-agnostic.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, Literal

import httpx

from contextbridge_core import git_snapshot
from contextbridge_core.errors import ContextBridgeError, ErrorCode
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
from contextbridge_core.schema.ops import CommitOpsRequest, CommitResult, ContextOp
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.primitives import AgentKind, HandoffTarget, SourceKind
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from contextbridge_core.schema.snapshot import ContextSnapshot, VersionMeta
from contextbridge_core.schema.tokens import TokenCreated, TokenCreateRequest, TokenSummary

API_PREFIX = "/api/v1"
_POLL_INTERVAL_SECONDS = 0.3
_POLL_TIMEOUT_SECONDS = 120.0
_TERMINAL_JOB_STATUSES = frozenset({"succeeded", "failed", "cancelled"})


def _not_supported(reason: str) -> ContextBridgeError:
    return ContextBridgeError(
        ErrorCode.VALIDATION_ERROR,
        f"Not available through a remote (cloud-mode) connection: {reason}",
    )


class RemoteContextBridge:
    """``base_url`` is the API server's origin (e.g. ``https://api.example.com``); ``token`` is a
    project-scoped API token. Pass a pre-built ``client`` (e.g. one using
    ``httpx.ASGITransport`` against the app in-process) for tests that want no real network I/O —
    the contract test suite does exactly this to run the same test bodies against both
    implementations without a live server."""

    def __init__(self, base_url: str, token: str, *, client: httpx.Client | None = None) -> None:
        self._token = token
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0)

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------ transport

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        try:
            error = response.json()["error"]
            raise ContextBridgeError(
                ErrorCode(error["code"]), error["message"], details=error.get("details") or {}
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise ContextBridgeError(
                ErrorCode.INTERNAL_ERROR,
                f"Unexpected response from the server (HTTP {response.status_code}).",
            ) from exc

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        response = self._client.request(
            method, f"{API_PREFIX}{path}", json=json_body, params=params, headers=self._headers()
        )
        self._raise_for_status(response)
        return response.json() if response.content else None

    def _get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def _post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._request("POST", path, json_body=body)

    def _patch(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._request("PATCH", path, json_body=body)

    def _delete(self, path: str) -> Any:
        return self._request("DELETE", path)

    # ------------------------------------------------------------------ health

    def health(self) -> HealthStatus:
        return HealthStatus.model_validate(self._get("/health"))

    # ------------------------------------------------------------------ local sign-in: browser-only

    def ensure_local_owner(self) -> UserInfo:
        raise _not_supported("local-mode-only concept; cloud mode has no single local owner")

    def issue_login_link(self) -> LoginLinkIssued:
        raise _not_supported("local sign-in links only exist in local mode")

    def exchange_login_code(self, code: str, ctx: RequestContext) -> SessionIssued:
        raise _not_supported("local sign-in links only exist in local mode")

    # ------------------------------------------------------------------ password sign-in: browser
    #
    # Registration, login, refresh and logout all establish a *browser session cookie* — there is
    # no JSON-body bearer token in their response to hand to a non-browser client. A human signs
    # in through the web UI and mints an API token there (POST /auth/tokens) for the CLI/MCP to
    # use instead; that flow is exercised directly against the REST API, not through this class.

    def create_user(self, *, email: str, password: str, display_name: str) -> UserInfo:
        raise _not_supported("register through the web UI, then mint an API token for the CLI")

    def login_with_password(self, email: str, password: str, ctx: RequestContext) -> SessionIssued:
        raise _not_supported("sign in through the web UI, then mint an API token for the CLI")

    def refresh_session(self, refresh_token: str, ctx: RequestContext) -> SessionIssued:
        raise _not_supported("refresh tokens are a browser-session concept")

    def logout(self, refresh_token: str | None) -> None:
        raise _not_supported("revoke the API token instead (cb token revoke)")

    # ------------------------------------------------------------------ sessions

    def authenticate_session(self, token: str) -> Actor:
        raise _not_supported("session/token validation happens server-side, not on this client")

    def get_me(self, actor: Actor) -> UserInfo:
        return UserInfo.model_validate(self._get("/auth/me"))

    # ------------------------------------------------------------------ API tokens

    def create_token(self, actor: Actor, request: TokenCreateRequest) -> TokenCreated:
        return TokenCreated.model_validate(
            self._post("/auth/tokens", request.model_dump(mode="json"))
        )

    def list_tokens(self, actor: Actor) -> list[TokenSummary]:
        return [TokenSummary.model_validate(t) for t in self._get("/auth/tokens")]

    def revoke_token(self, actor: Actor, token_id: str) -> None:
        self._delete(f"/auth/tokens/{token_id}")

    def authenticate_token(self, token: str) -> Actor:
        raise _not_supported("session/token validation happens server-side, not on this client")

    # ------------------------------------------------------------------ projects and context engine

    def create_project(self, actor: Actor, request: ProjectCreateRequest) -> ProjectSummary:
        return ProjectSummary.model_validate(
            self._post("/projects", request.model_dump(mode="json"))
        )

    def get_project(self, actor: Actor, project_id: str) -> ProjectSummary:
        return ProjectSummary.model_validate(self._get(f"/projects/{project_id}"))

    def list_projects(self, actor: Actor) -> list[ProjectSummary]:
        return [ProjectSummary.model_validate(p) for p in self._get("/projects")]

    def resolve_project_by_slug(self, slug: str) -> str | None:
        for project in self._get("/projects"):
            if project["slug"] == slug:
                id_: str = project["id"]
                return id_
        return None

    def set_mcp_auto_apply(self, actor: Actor, project_id: str, enabled: bool) -> ProjectSummary:
        return ProjectSummary.model_validate(
            self._patch(f"/projects/{project_id}/mcp-auto-apply", {"enabled": enabled})
        )

    def delete_project(self, actor: Actor, project_id: str) -> None:
        self._delete(f"/projects/{project_id}")

    def list_audit_log(self, actor: Actor, project_id: str) -> list[AuditEntry]:
        return [AuditEntry.model_validate(e) for e in self._get(f"/projects/{project_id}/audit")]

    def get_context(self, actor: Actor, project_id: str) -> ProjectContext:
        return ProjectContext.model_validate(self._get(f"/projects/{project_id}/context"))

    def get_quality(self, actor: Actor, project_id: str) -> QualityReport:
        return QualityReport.model_validate(self._get(f"/projects/{project_id}/quality"))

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
        if source_kind != "manual" or session_id is not None or agent is not None:
            raise _not_supported(
                "POST /context/ops only ever commits as a manual, human-authored edit"
            )
        body = CommitOpsRequest(base_version=base_version, ops=ops, message=message)
        return CommitResult.model_validate(
            self._post(f"/projects/{project_id}/context/ops", body.model_dump(mode="json"))
        )

    def list_versions(self, actor: Actor, project_id: str) -> list[VersionMeta]:
        return [
            VersionMeta.model_validate(v) for v in self._get(f"/projects/{project_id}/versions")
        ]

    def get_version(self, actor: Actor, project_id: str, number: int) -> ContextSnapshot:
        return ContextSnapshot.model_validate(
            self._get(f"/projects/{project_id}/versions/{number}")
        )

    def diff_versions(
        self, actor: Actor, project_id: str, from_number: int, to_number: int
    ) -> ContextDiff:
        return ContextDiff.model_validate(
            self._get(f"/projects/{project_id}/diff", params={"from": from_number, "to": to_number})
        )

    def restore(self, actor: Actor, project_id: str, version_number: int) -> CommitResult:
        return CommitResult.model_validate(
            self._post(f"/projects/{project_id}/versions/{version_number}/restore")
        )

    def changes_since(self, actor: Actor, project_id: str, since_version: int) -> ChangesSince:
        return ChangesSince.model_validate(
            self._get(f"/projects/{project_id}/changes", params={"since": since_version})
        )

    # ------------------------------------------------------------------ agent sessions

    def create_session(
        self, actor: Actor, project_id: str, request: SessionCreateRequest
    ) -> SessionSummary:
        return SessionSummary.model_validate(
            self._post(f"/projects/{project_id}/sessions", request.model_dump(mode="json"))
        )

    def update_session(
        self, actor: Actor, project_id: str, session_id: str, request: SessionUpdateRequest
    ) -> SessionSummary:
        return SessionSummary.model_validate(
            self._patch(
                f"/projects/{project_id}/sessions/{session_id}", request.model_dump(mode="json")
            )
        )

    def list_sessions(self, actor: Actor, project_id: str) -> list[SessionSummary]:
        return [
            SessionSummary.model_validate(s) for s in self._get(f"/projects/{project_id}/sessions")
        ]

    # ------------------------------------------------------------------ imports and proposals

    def start_import(
        self, actor: Actor, project_id: str, request: ImportCreateRequest
    ) -> ImportStartResult:
        return ImportStartResult.model_validate(
            self._post(f"/projects/{project_id}/imports", request.model_dump(mode="json"))
        )

    def run_import_job(self, import_id: str, job_id: str, raw_text: str) -> None:
        """Local mode runs the pipeline synchronously here; the server already started it as a
        background task the moment ``start_import``'s POST returned. This polls the same
        ``GET /jobs/{id}`` the web UI polls until it reaches a terminal state, so the *rest* of
        this class's callers (``cb save``, ``cb demo``) can stay written as if the whole thing
        were synchronous, exactly like they already are for local mode."""
        deadline = time.monotonic() + _POLL_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            job = self._get(f"/jobs/{job_id}")
            if job["status"] in _TERMINAL_JOB_STATUSES:
                return
            time.sleep(_POLL_INTERVAL_SECONDS)
        raise ContextBridgeError(ErrorCode.JOB_INTERRUPTED, "Timed out waiting for the import.")

    def get_import(self, actor: Actor, project_id: str, import_id: str) -> ImportView:
        return ImportView.model_validate(self._get(f"/projects/{project_id}/imports/{import_id}"))

    def list_imports(self, actor: Actor, project_id: str) -> list[ImportView]:
        return [ImportView.model_validate(i) for i in self._get(f"/projects/{project_id}/imports")]

    def get_job(self, actor: Actor, job_id: str) -> JobView:
        return JobView.model_validate(self._get(f"/jobs/{job_id}"))

    def get_proposal(self, actor: Actor, project_id: str, proposal_id: str) -> ProposalView:
        return ProposalView.model_validate(
            self._get(f"/projects/{project_id}/proposals/{proposal_id}")
        )

    def apply_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: ApplyProposalRequest
    ) -> ApplyResult:
        return ApplyResult.model_validate(
            self._post(
                f"/projects/{project_id}/proposals/{proposal_id}/apply",
                request.model_dump(mode="json"),
            )
        )

    def reject_proposal(
        self, actor: Actor, project_id: str, proposal_id: str, request: RejectProposalRequest
    ) -> None:
        self._post(
            f"/projects/{project_id}/proposals/{proposal_id}/reject",
            request.model_dump(mode="json"),
        )

    def update_context_from_agent(
        self, actor: Actor, project_id: str, request: AgentUpdateRequest
    ) -> AgentUpdateResult:
        raise _not_supported(
            "MCP-only; cloud mode's MCP transport calls the server in-process instead"
        )

    def apply_auto_changes(
        self, actor: Actor, project_id: str, proposal_id: str
    ) -> AgentUpdateResult:
        raise _not_supported(
            "MCP-only; cloud mode's MCP transport calls the server in-process instead"
        )

    def import_package(self, actor: Actor, project_id: str, raw_package: str) -> ProposalView:
        return ProposalView.model_validate(
            self._post(f"/projects/{project_id}/imports/package", {"raw_package": raw_package})
        )

    # ------------------------------------------------------------------ handoffs and export

    def render_context(
        self, actor: Actor, project_id: str, *, target: HandoffTarget, budget_tokens: int | None
    ) -> ContextPreview:
        raise _not_supported(
            "render_context has no REST route (MCP-only, called in-process in cloud mode); "
            "use create_handoff or validate_handoff instead"
        )

    def validate_handoff(
        self, actor: Actor, project_id: str, request: HandoffValidateRequest
    ) -> ValidationResult:
        return ValidationResult.model_validate(
            self._post(f"/projects/{project_id}/handoffs/validate", request.model_dump(mode="json"))
        )

    def create_handoff(
        self, actor: Actor, project_id: str, request: HandoffCreateRequest
    ) -> HandoffDetail:
        return HandoffDetail.model_validate(
            self._post(f"/projects/{project_id}/handoffs", request.model_dump(mode="json"))
        )

    def get_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> HandoffDetail:
        return HandoffDetail.model_validate(
            self._get(f"/projects/{project_id}/handoffs/{handoff_id}")
        )

    def list_handoffs(self, actor: Actor, project_id: str) -> list[HandoffSummary]:
        return [
            HandoffSummary.model_validate(h) for h in self._get(f"/projects/{project_id}/handoffs")
        ]

    def publish_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> ProjectSummary:
        return ProjectSummary.model_validate(
            self._post(f"/projects/{project_id}/handoffs/{handoff_id}/publish")
        )

    def unpublish_handoff(self, actor: Actor, project_id: str) -> ProjectSummary:
        return ProjectSummary.model_validate(
            self._delete(f"/projects/{project_id}/handoffs/publish")
        )

    def download_handoff(
        self,
        actor: Actor,
        project_id: str,
        handoff_id: str,
        target_format: Literal["json", "markdown"],
    ) -> tuple[str, str]:
        response = self._client.request(
            "GET",
            f"{API_PREFIX}/projects/{project_id}/handoffs/{handoff_id}/download",
            params={"format": target_format},
            headers=self._headers(),
        )
        self._raise_for_status(response)
        return response.text, response.headers.get("content-type", "text/plain")

    def export(self, actor: Actor, project_id: str) -> ContextPackage:
        return ContextPackage.model_validate(self._get(f"/projects/{project_id}/export"))

    # ------------------------------------------------------------------ git verification

    def get_git_state(self, actor: Actor, project_id: str) -> GitStateSummary | None:
        result = self._get(f"/projects/{project_id}/git")
        return GitStateSummary.model_validate(result) if result is not None else None

    def sync_git(self, actor: Actor, project_id: str) -> GitStateSummary:
        """Cloud mode (PLAN §11.2, R3): `git` never runs on the server. This collects a snapshot
        *locally*, on whatever machine this process is running on, and uploads it — the one port
        method whose Local and Remote implementations genuinely differ in substance, not just
        transport, because "where does `git` run" is the entire point of cloud mode's Git story."""
        project = self.get_project(actor, project_id)
        if not project.repo_path:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR, "This project has no repository path configured."
            )
        snapshot = git_snapshot.collect_snapshot(project.repo_path)
        return self.record_git_snapshot(actor, project_id, snapshot)

    def record_git_snapshot(
        self, actor: Actor, project_id: str, snapshot: GitSnapshotUpload
    ) -> GitStateSummary:
        return GitStateSummary.model_validate(
            self._post(f"/projects/{project_id}/git/snapshots", snapshot.model_dump(mode="json"))
        )

    # ------------------------------------------------------------------ conflicts

    def list_conflicts(
        self, actor: Actor, project_id: str, status: str | None
    ) -> list[ConflictView]:
        params = {"status": status} if status is not None else None
        return [
            ConflictView.model_validate(c)
            for c in self._get(f"/projects/{project_id}/conflicts", params=params)
        ]

    def resolve_conflict(
        self, actor: Actor, project_id: str, conflict_id: str, request: ResolveConflictRequest
    ) -> ConflictView:
        return ConflictView.model_validate(
            self._post(
                f"/projects/{project_id}/conflicts/{conflict_id}/resolve",
                request.model_dump(mode="json"),
            )
        )


if TYPE_CHECKING:
    # A static, compile-time check that this class really does satisfy every method
    # ContextBridgePort declares — mypy --strict verifies this on every `make check` (the same
    # protocol conformance LocalContextBridge already gets wherever it's passed as `port=`).
    from contextbridge_core.port import ContextBridgePort

    def _conforms(bridge: RemoteContextBridge) -> ContextBridgePort:
        return bridge
