"""``HandoffService``: validate, create, and read handoffs, and the plain export (PLAN §12.2,
§14.1). ``validate``/``render``/the selection helpers are pure (``domain.handoff``); this class is
the "store" step, plus the read paths.
"""

import json
from datetime import datetime
from typing import Literal, cast

from sqlalchemy.orm import Session

from contextbridge_core import __version__
from contextbridge_core.domain.authz import Action
from contextbridge_core.domain.handoff import (
    INSTRUCTIONS_VERSION,
    included_item_ids,
    render,
    select_for_budget,
    validate,
)
from contextbridge_core.domain.tokens import estimate_tokens
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.ids import new_id
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import Handoff
from contextbridge_core.infra.db.repositories import (
    AuditLogRepository,
    ContextVersionRepository,
    HandoffRepository,
    ImportRepository,
    ProjectRepository,
    new_audit_log,
)
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.canonical import sha256_hex
from contextbridge_core.schema.handoff import (
    ContextPreview,
    HandoffCreateRequest,
    HandoffDetail,
    HandoffSummary,
    HandoffValidateRequest,
    ValidationCheck,
    ValidationResult,
)
from contextbridge_core.schema.package import (
    ContextPackage,
    HandoffInfo,
    PackageIntegrity,
    PackageLive,
)
from contextbridge_core.schema.primitives import HandoffTarget, TokenMethod
from contextbridge_core.schema.project import ProjectSummary
from contextbridge_core.schema.snapshot import TokenEstimate
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.context import ContextService
from contextbridge_core.services.interfaces import Clock


class HandoffService:
    def __init__(
        self, database: Database, context: ContextService, auth: AuthService, clock: Clock
    ) -> None:
        self._db = database
        self._context = context
        self._auth = auth
        self._clock = clock

    def validate_handoff(
        self, actor: Actor, project_id: str, request: HandoffValidateRequest
    ) -> ValidationResult:
        ctx = self._context.get_context(actor, project_id)
        repo_linked = bool(self._context.get_project(actor, project_id).repo_path)
        return validate(
            ctx.content,
            pending_proposals=ctx.live.pending_proposals,
            session_count=len(ctx.live.sessions),
            budget_tokens=request.budget_tokens,
            target=request.target,
            version=ctx.meta.version,
            project_name=ctx.meta.project_name,
            generated_at=self._clock.now(),
            open_conflicts=ctx.live.open_conflicts,
            git=ctx.live.git,
            repo_linked=repo_linked,
        )

    def render_context(
        self, actor: Actor, project_id: str, *, target: HandoffTarget, budget_tokens: int | None
    ) -> ContextPreview:
        """PLAN §15.5's ``get_project_context`` MCP tool: read-only, so unlike ``create_handoff``
        this never stores anything, and never blocks on validation warnings — an agent asking for
        its context should get an answer, not a refusal it can't override with a checkbox."""
        self._auth.authorize(actor, project_id, Action.READ)
        ctx = self._context.get_context(actor, project_id)
        now = self._clock.now()
        if budget_tokens is not None:
            selected_content, omitted = select_for_budget(
                ctx.content, budget_tokens=budget_tokens, target=target, version=ctx.meta.version,
                project_name=ctx.meta.project_name, generated_at=now,
                open_conflicts=ctx.live.open_conflicts, git=ctx.live.git,
            )  # fmt: skip
        else:
            selected_content, omitted = ctx.content, {}
        markdown = render(
            target, version=ctx.meta.version, project_name=ctx.meta.project_name,
            generated_at=now, content=selected_content, open_conflicts=ctx.live.open_conflicts,
            git=ctx.live.git, omitted=omitted,
        )  # fmt: skip
        return ContextPreview(
            target=target,
            budget_tokens=budget_tokens,
            content_markdown=markdown,
            output_token_estimate=TokenEstimate(
                value=estimate_tokens(markdown), method="heuristic_v1"
            ),
            quality_score=ctx.live.quality.score,
        )

    def create_handoff(
        self, actor: Actor, project_id: str, request: HandoffCreateRequest
    ) -> HandoffDetail:
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        ctx = self._context.get_context(actor, project_id)
        repo_linked = bool(self._context.get_project(actor, project_id).repo_path)
        now = self._clock.now()

        result = validate(
            ctx.content,
            pending_proposals=ctx.live.pending_proposals,
            session_count=len(ctx.live.sessions),
            budget_tokens=request.budget_tokens,
            target=request.target,
            version=ctx.meta.version,
            project_name=ctx.meta.project_name,
            generated_at=now,
            open_conflicts=ctx.live.open_conflicts,
            git=ctx.live.git,
            repo_linked=repo_linked,
        )
        blocking = next(
            (c for c in result.checks if c.severity == "blocking" and not c.passed), None
        )
        if blocking is not None:
            raise ContextBridgeError(ErrorCode.HANDOFF_BUDGET_TOO_SMALL, blocking.message)
        if result.has_warnings and not request.override_warnings:
            warnings = "; ".join(
                c.message for c in result.checks if c.severity == "warning" and not c.passed
            )
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR,
                f"This handoff has warnings: {warnings} "
                "Set override_warnings=true to create it anyway.",
            )

        full_markdown = render(
            request.target,
            version=ctx.meta.version,
            project_name=ctx.meta.project_name,
            generated_at=now,
            content=ctx.content,
            open_conflicts=ctx.live.open_conflicts,
            git=ctx.live.git,
        )
        full_context_tokens = estimate_tokens(full_markdown)

        if request.budget_tokens is not None:
            # PLAN §12.4: mandatory items (plus the fixed header, conflicts and Git warnings) are
            # always kept; the rest is filled greedily until the budget runs out.
            selected_content, omitted = select_for_budget(
                ctx.content,
                budget_tokens=request.budget_tokens,
                target=request.target,
                version=ctx.meta.version,
                project_name=ctx.meta.project_name,
                generated_at=now,
                open_conflicts=ctx.live.open_conflicts,
                git=ctx.live.git,
            )
            markdown = render(
                request.target,
                version=ctx.meta.version,
                project_name=ctx.meta.project_name,
                generated_at=now,
                content=selected_content,
                open_conflicts=ctx.live.open_conflicts,
                git=ctx.live.git,
                omitted=omitted,
            )
        else:
            selected_content, omitted, markdown = ctx.content, {}, full_markdown

        item_ids = included_item_ids(selected_content)
        output_tokens = estimate_tokens(markdown)
        source_tokens = self._source_token_estimate(project_id)

        live = PackageLive(
            sessions=ctx.live.sessions,
            open_conflicts=ctx.live.open_conflicts,
            git=ctx.live.git,
            quality=ctx.live.quality,
        )
        handoff_info = HandoffInfo(
            target=request.target,
            budget_tokens=request.budget_tokens,
            included_item_ids=item_ids,
            omitted=omitted,
            instructions_version=INSTRUCTIONS_VERSION,
            rendered_markdown_sha256=sha256_hex(markdown),
        )
        package = ContextPackage(
            format="contextbridge.package",
            format_version="1.0",
            generator=f"contextbridge/{__version__}",
            exported_at=now,
            meta=ctx.meta,
            content=ctx.content,
            live=live,
            handoff=handoff_info,
            integrity=PackageIntegrity(content_hash=ctx.meta.content_hash),
        )

        handoff_id = new_id("hof")
        last_agent = ctx.live.sessions[-1].agent if ctx.live.sessions else None
        with self._db.transaction() as session:
            version_row = ContextVersionRepository(session).get(project_id, ctx.meta.version)
            if version_row is None:
                raise ContextBridgeError(ErrorCode.INTERNAL_ERROR, "Head version row is missing.")
            row = Handoff(
                id=handoff_id,
                project_id=project_id,
                version_id=version_row.id,
                git_snapshot_id=None,
                source_agent=last_agent,
                target=request.target,
                budget_tokens=request.budget_tokens,
                content_markdown=markdown,
                package=package.model_dump(mode="json"),
                source_token_estimate=source_tokens,
                output_token_estimate=output_tokens,
                full_context_token_estimate=full_context_tokens,
                token_method="heuristic_v1",
                quality_score=ctx.live.quality.score,
                validation=[check.model_dump(mode="json") for check in result.checks],
                warnings_overridden=request.override_warnings,
                created_by_user_id=actor.user_id,
                created_by_token_id=actor.token_id,
                created_at=now,
            )
            HandoffRepository(session).add(project_id, row)
            self._audit(
                session,
                project_id,
                actor,
                "handoff.created",
                now,
                entity_type="handoff",
                entity_id=handoff_id,
            )
        return self._to_detail(row)

    def _source_token_estimate(self, project_id: str) -> int | None:
        """PLAN §12.6: the sum of `raw_token_estimate` for imports that actually contributed to
        the current content (those whose proposal was applied). NULL if there are none."""
        with self._db.transaction() as session:
            applied = [
                row
                for row in ImportRepository(session).list_all(project_id)
                if row.status == "applied"
            ]
        return sum(row.raw_token_estimate for row in applied) if applied else None

    def get_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> HandoffDetail:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            row = HandoffRepository(session).get(project_id, handoff_id)
            if row is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Handoff not found.")
            return self._to_detail(row)

    def list_handoffs(self, actor: Actor, project_id: str) -> list[HandoffSummary]:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            rows = HandoffRepository(session).list_all(project_id)
            return [self._to_summary(row) for row in rows]

    def publish_handoff(self, actor: Actor, project_id: str, handoff_id: str) -> ProjectSummary:
        """PLAN §12.1: "Publish for MCP" marks one handoff as ``projects.published_handoff_id``,
        which the MCP resource ``contextbridge://project/handoff/latest`` then serves. Owner-only
        (``Action.ADMIN``), matching the other MCP-exposure policy a project owner controls
        (``set_mcp_auto_apply``) — publishing decides what an MCP client can read, same class of
        decision as whether one may write."""
        self._auth.authorize(actor, project_id, Action.ADMIN)
        with self._db.transaction() as session:
            if HandoffRepository(session).get(project_id, handoff_id) is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Handoff not found.")
            project = ProjectRepository(session).get(project_id)
            if project is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            project.published_handoff_id = handoff_id
        return self._context.get_project(actor, project_id)

    def unpublish_handoff(self, actor: Actor, project_id: str) -> ProjectSummary:
        self._auth.authorize(actor, project_id, Action.ADMIN)
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            if project is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            project.published_handoff_id = None
        return self._context.get_project(actor, project_id)

    def download_handoff(
        self,
        actor: Actor,
        project_id: str,
        handoff_id: str,
        target_format: Literal["json", "markdown"],
    ) -> tuple[str, str]:
        """Returns ``(content, media_type)``."""
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            row = HandoffRepository(session).get(project_id, handoff_id)
            if row is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Handoff not found.")
            if target_format == "markdown":
                return row.content_markdown, "text/markdown; charset=utf-8"
            return json.dumps(row.package, indent=2, sort_keys=True), "application/json"

    def export(self, actor: Actor, project_id: str) -> ContextPackage:
        ctx = self._context.get_context(actor, project_id)
        now = self._clock.now()
        live = PackageLive(
            sessions=ctx.live.sessions,
            open_conflicts=ctx.live.open_conflicts,
            git=ctx.live.git,
            quality=ctx.live.quality,
        )
        package = ContextPackage(
            format="contextbridge.package",
            format_version="1.0",
            generator=f"contextbridge/{__version__}",
            exported_at=now,
            meta=ctx.meta,
            content=ctx.content,
            live=live,
            handoff=None,
            integrity=PackageIntegrity(content_hash=ctx.meta.content_hash),
        )
        with self._db.transaction() as session:
            self._audit(session, project_id, actor, "context.export", now, entity_type="project")
        return package

    def _audit(
        self,
        session: Session,
        project_id: str | None,
        actor: Actor,
        action: str,
        now: datetime,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
    ) -> None:
        AuditLogRepository(session).append(
            project_id,
            new_audit_log(
                new_id("aud"),
                project_id,
                actor_kind=actor.kind,
                actor_user_id=actor.user_id,
                actor_token_id=actor.token_id,
                action=action,
                now=now,
                entity_type=entity_type,
                entity_id=entity_id,
            ),
        )

    def _to_summary(self, row: Handoff) -> HandoffSummary:
        target = cast(HandoffTarget, row.target)
        method = cast(TokenMethod, row.token_method)
        return HandoffSummary(
            id=row.id,
            target=target,
            budget_tokens=row.budget_tokens,
            output_token_estimate=TokenEstimate(value=row.output_token_estimate, method=method),
            full_context_token_estimate=TokenEstimate(
                value=row.full_context_token_estimate, method=method
            ),
            source_token_estimate=(
                TokenEstimate(value=row.source_token_estimate, method=method)
                if row.source_token_estimate is not None
                else None
            ),
            quality_score=row.quality_score,
            warnings_overridden=row.warnings_overridden,
            created_at=row.created_at,
        )

    def _to_detail(self, row: Handoff) -> HandoffDetail:
        summary = self._to_summary(row)
        return HandoffDetail(
            **summary.model_dump(),
            content_markdown=row.content_markdown,
            validation=[ValidationCheck.model_validate(item) for item in row.validation],
        )
