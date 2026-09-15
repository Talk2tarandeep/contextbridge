"""ContextService: project creation and the context engine (PLAN §10.2, §14.1).

Unlike ``AuthService`` (which takes storage as injected Protocols, each opening its own short
transaction), this service takes the ``Database`` itself. Project creation, a commit, and session
management each need one transaction spanning several repositories plus the content store, and
that unit-of-work shape does not fit the single-store-per-call pattern used for authentication.
Both are legitimate shapes for a services-layer class; which one to use is dictated by whether an
operation is naturally one repository (auth) or several (the context engine).
"""

from datetime import datetime
from typing import Literal, cast

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from contextbridge_core.domain.authz import Action
from contextbridge_core.domain.diff import diff as diff_content
from contextbridge_core.domain.diff import ops_from_diff, summarize_changes
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.domain.quality import (
    STALE_PROPOSAL_AFTER,
    compute_content_score,
    compute_quality,
)
from contextbridge_core.domain.tokens import estimate_tokens
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.ids import new_id
from contextbridge_core.infra.db.content_store import SqlContentStore
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import (
    AgentSession,
    Conflict,
    ContextVersion,
    Project,
)
from contextbridge_core.infra.db.repositories import (
    AgentSessionRepository,
    AuditLogRepository,
    ConflictRepository,
    ContextHeadRepository,
    ContextVersionRepository,
    GitSnapshotRepository,
    MembershipRepository,
    ProjectRepository,
    ProposalRepository,
    UserRepository,
    new_audit_log,
)
from contextbridge_core.schema.audit import AuditEntry
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.canonical import canonical_json, content_hash
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.diff import ChangesSince, ContextDiff
from contextbridge_core.schema.live import (
    ConflictSummary,
    LiveState,
    ProjectContext,
    QualityReport,
    SessionSummary,
)
from contextbridge_core.schema.ops import CommitResult, ContextOp, SetDocument
from contextbridge_core.schema.primitives import AgentKind, SourceKind
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from contextbridge_core.schema.snapshot import ContextSnapshot, TokenEstimate, VersionMeta
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.git import compute_git_state
from contextbridge_core.services.interfaces import Clock, EventPublisher


class ContextService:
    def __init__(
        self, database: Database, auth: AuthService, clock: Clock, events: EventPublisher
    ) -> None:
        self._db = database
        self._auth = auth
        self._clock = clock
        self._events = events

    # ------------------------------------------------------------------ projects

    def create_project(self, actor: Actor, request: ProjectCreateRequest) -> ProjectSummary:
        """Any signed-in user may create a project; they become its owner. Creates v1 from the
        create form (PLAN §19 Phase 5)."""
        if actor.user_id is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")
        now = self._clock.now()
        project_id = new_id("prj")
        project = Project(
            id=project_id,
            owner_id=actor.user_id,
            slug=request.slug,
            name=request.name,
            repo_path=request.repo_path,
            repo_remote_url=None,
            status="active",
            settings={},
            published_handoff_id=None,
            last_activity_at=now,
            created_at=now,
            updated_at=now,
        )
        with self._db.transaction() as session:
            try:
                ProjectRepository(session).add(project_id, project)
                session.flush()
            except IntegrityError as exc:
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR,
                    f"You already have a project with the slug '{request.slug}'.",
                ) from exc
            MembershipRepository(session).set_role(project_id, actor.user_id, "owner", now)

            content = ContextContent()
            doc_ops: list[ContextOp] = []
            if request.description:
                doc_ops.append(
                    SetDocument(field="description", value={"text": request.description})
                )
            if request.goal:
                doc_ops.append(SetDocument(field="goal", value={"text": request.goal}))
            if doc_ops:
                content = apply_ops(
                    content, doc_ops, OpContext(version=1, now=now, source_kind="manual")
                )

            self._write_version(
                session,
                project_id,
                content,
                number=1,
                parent_number=None,
                content_hash_value=content_hash(content),
                change_summary=summarize_changes(ContextContent(), content),
                message="Project created",
                source_kind="manual",
                session_id=None,
                actor=actor,
                now=now,
            )
            self._audit(
                session,
                project_id,
                actor,
                "project.create",
                now,
                entity_type="project",
                entity_id=project_id,
            )
        return self._to_project_summary(project, head_number=1)

    def get_project(self, actor: Actor, project_id: str) -> ProjectSummary:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            if project is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            head = ContextHeadRepository(session).get(project_id)
            head_number = head.head_number if head is not None else 1
        return self._to_project_summary(project, head_number=head_number)

    def list_projects(self, actor: Actor) -> list[ProjectSummary]:
        """Every project has exactly one owner today (no sharing yet — PLAN §19 Phase 9), so
        "projects visible to this actor" is just "projects this actor owns"."""
        if actor.user_id is None:
            raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")
        with self._db.transaction() as session:
            projects = ProjectRepository(session).list_for_owner(actor.user_id)
            summaries = []
            for project in projects:
                head = ContextHeadRepository(session).get(project.id)
                head_number = head.head_number if head is not None else 1
                summaries.append(self._to_project_summary(project, head_number=head_number))
        return summaries

    def set_mcp_auto_apply(self, actor: Actor, project_id: str, enabled: bool) -> ProjectSummary:
        """PLAN §15.4: whether a clean AUTO-class ``update_context``/``save_context`` change
        auto-applies, or every MCP write sits as a pending proposal for a human to review. Off by
        default (S2: deny by default) — an owner opts a project in explicitly."""
        self._auth.authorize(actor, project_id, Action.ADMIN)
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            if project is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            project.settings = {**project.settings, "mcp_auto_apply": enabled}
            head = ContextHeadRepository(session).get(project_id)
            head_number = head.head_number if head is not None else 1
        return self._to_project_summary(project, head_number=head_number)

    def resolve_project_by_slug(self, slug: str) -> str | None:
        """PLAN §15.3: turn ``--project <slug>`` into a project id at MCP startup, before there is
        a token to authenticate with. Local mode only, matching stdio MCP's own scope (ADR-009) —
        the local DB is already on the caller's machine, so this carries no new trust boundary
        (§15.9's own "honest limit" note). Looks up the single local owner's projects only; there
        is nothing else to search in local mode."""
        with self._db.transaction() as session:
            owner = UserRepository(session).get_local_owner()
            if owner is None:
                return None
            project = ProjectRepository(session).get_by_slug(owner.id, slug)
            return project.id if project is not None else None

    def _to_project_summary(self, project: Project, *, head_number: int) -> ProjectSummary:
        return ProjectSummary(
            id=project.id,
            slug=project.slug,
            name=project.name,
            repo_path=project.repo_path,
            status=project.status,  # type: ignore[arg-type]
            head_number=head_number,
            mcp_auto_apply=bool(project.settings.get("mcp_auto_apply", False)),
            published_handoff_id=project.published_handoff_id,
            created_at=project.created_at,
            last_activity_at=project.last_activity_at,
        )

    # ------------------------------------------------------------------ context

    def get_context(self, actor: Actor, project_id: str) -> ProjectContext:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            head = ContextHeadRepository(session).get(project_id)
            if project is None or head is None:
                raise ContextBridgeError(
                    ErrorCode.INTERNAL_ERROR, f"Project {project_id} is missing its rows."
                )
            content = SqlContentStore(session).load(project_id)
            version = ContextVersionRepository(session).get(project_id, head.head_number)
            if version is None:
                raise ContextBridgeError(
                    ErrorCode.INTERNAL_ERROR, f"Project {project_id} is missing its head version."
                )
            session_rows = AgentSessionRepository(session).list_all(project_id)
            pending_proposal_rows = ProposalRepository(session).list_pending(project_id)
            conflict_rows = ConflictRepository(session).list_by_status(project_id, "unresolved")

        sessions_by_id = {row.id: row for row in session_rows}
        summaries = [self._to_session_summary(row) for row in session_rows]
        meta = self._to_version_meta(project, version, sessions_by_id)
        open_conflicts = [self._to_conflict_summary(row, sessions_by_id) for row in conflict_rows]
        active_task_ids = [task.id for task in content.tasks if task.status == "active"]
        # AgentSessionRepository.list_all is chronological (ULID order), so the last row is the
        # most recently created session.
        last_agent = cast(AgentKind, session_rows[-1].agent) if session_rows else None
        now = self._clock.now()
        git_state = compute_git_state(self._db, project_id, content, now)
        has_stale_pending_proposal = any(
            now - row.created_at > STALE_PROPOSAL_AFTER for row in pending_proposal_rows
        )
        live = LiveState(
            # A real "what am I working on" signal only when there's exactly one candidate;
            # ambiguity resolution (or a human picking one) is a later phase's concern.
            current_task_id=active_task_ids[0] if len(active_task_ids) == 1 else None,
            sessions=summaries,
            last_agent=last_agent,
            open_conflicts=open_conflicts,
            pending_proposals=len(pending_proposal_rows),
            git=git_state,
            quality=compute_quality(
                content,
                git=git_state,
                unresolved_conflicts=len(conflict_rows),
                has_stale_pending_proposal=has_stale_pending_proposal,
                session_count=len(session_rows),
                now=now,
            ),
            computed_at=now,
        )
        return ProjectContext(meta=meta, content=content, live=live)

    def get_quality(self, actor: Actor, project_id: str) -> QualityReport:
        """``GET /projects/{pid}/quality`` (PLAN §14.1): the same live report ``get_context``
        computes, on its own so a caller that only wants the score doesn't have to fetch and
        validate the whole content payload."""
        return self.get_context(actor, project_id).live.quality

    def commit(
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
        required_action: Action = Action.WRITE,
    ) -> CommitResult:
        """The §10.2 commit protocol. Runs in one transaction; ``lock_head`` takes the row lock
        (Postgres) or relies on the SQLite write transaction already being exclusive.

        ``required_action`` defaults to ``WRITE`` (a human or agent choosing to apply arbitrary
        ops). ``ImportService.apply_auto_changes`` passes ``PROPOSE`` for its one narrow case: a
        system-classified, ``AUTO``-class-only op list that a project owner has already
        pre-authorized in full by turning ``mcp_auto_apply`` on (itself an ``ADMIN``-gated
        setting) — the caller never chooses the ops, so this is not "grant PROPOSE tokens WRITE."
        """
        self._auth.authorize(actor, project_id, required_action)
        now = self._clock.now()
        with self._db.transaction() as session:
            if (
                session_id is not None
                and AgentSessionRepository(session).get(project_id, session_id) is None
            ):
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Session {session_id!r} does not exist."
                )
            store = SqlContentStore(session)
            head_number = store.lock_head(project_id)
            if head_number != base_version:
                raise ContextBridgeError(
                    ErrorCode.VERSION_CONFLICT,
                    f"Context changed since you loaded it (you: v{base_version}, "
                    f"now: v{head_number}). Reload and try again.",
                )
            old_content = store.load(project_id)
            op_ctx = OpContext(
                version=head_number + 1,
                now=now,
                source_kind=source_kind,
                session_id=session_id,
                agent=agent,
            )
            new_content = apply_ops(old_content, ops, op_ctx)
            new_hash = content_hash(new_content)
            if new_hash == content_hash(old_content):
                raise ContextBridgeError(
                    ErrorCode.NO_CHANGES, "Nothing changed, so no new version was created."
                )

            change_summary = summarize_changes(old_content, new_content)
            self._write_version(
                session,
                project_id,
                new_content,
                number=head_number + 1,
                parent_number=head_number,
                content_hash_value=new_hash,
                change_summary=change_summary,
                message=message,
                source_kind=source_kind,
                session_id=session_id,
                actor=actor,
                now=now,
            )
            project = ProjectRepository(session).get(project_id)
            if project is not None:
                project.last_activity_at = now
            self._audit(
                session, project_id, actor, "context.commit", now, entity_type="context_version"
            )
        new_version = head_number + 1
        # Published only after the transaction above has committed clean, so a listener that
        # fetches the version right away never races an in-flight write (PLAN §19 Phase 17).
        self._events.publish(
            project_id=project_id,
            event="context.version_created",
            data={"version": new_version, "message": message, "change_summary": change_summary},
        )
        return CommitResult(version=new_version, change_summary=change_summary)

    def list_versions(self, actor: Actor, project_id: str) -> list[VersionMeta]:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            rows = ContextVersionRepository(session).list_all(project_id)
            sessions_by_id = {
                row.id: row for row in AgentSessionRepository(session).list_all(project_id)
            }
        if project is None:
            raise ContextBridgeError(
                ErrorCode.INTERNAL_ERROR, f"Project {project_id} is missing its row."
            )
        return [self._to_version_meta(project, row, sessions_by_id) for row in rows]

    def get_version(self, actor: Actor, project_id: str, number: int) -> ContextSnapshot:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            version = ContextVersionRepository(session).get(project_id, number)
            if project is None or version is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, f"Version {number} not found.")
            sessions_by_id = {
                row.id: row for row in AgentSessionRepository(session).list_all(project_id)
            }
            meta = self._to_version_meta(project, version, sessions_by_id)
        return ContextSnapshot(meta=meta, content=ContextContent(**version.snapshot))

    def diff_versions(
        self, actor: Actor, project_id: str, from_number: int, to_number: int
    ) -> ContextDiff:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            from_version = ContextVersionRepository(session).get(project_id, from_number)
            to_version = ContextVersionRepository(session).get(project_id, to_number)
            if from_version is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, f"Version {from_number} not found.")
            if to_version is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, f"Version {to_number} not found.")
            from_content = ContextContent(**from_version.snapshot)
            to_content = ContextContent(**to_version.snapshot)
        return diff_content(
            from_content, to_content, from_version=from_number, to_version=to_number
        )

    def restore(self, actor: Actor, project_id: str, version_number: int) -> CommitResult:
        """PLAN §10.4: compute the ops that turn the current head into ``version_number``'s
        content, and commit them like any other change (through the usual optimistic-locking
        ``commit``), so a restore is just another version — history is never rewritten."""
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            target_version = ContextVersionRepository(session).get(project_id, version_number)
            if target_version is None:
                raise ContextBridgeError(
                    ErrorCode.NOT_FOUND, f"Version {version_number} not found."
                )
            target_content = ContextContent(**target_version.snapshot)
            head = ContextHeadRepository(session).get(project_id)
            head_number = head.head_number if head is not None else 1
            head_content = SqlContentStore(session).load(project_id)
        ops = ops_from_diff(head_content, target_content)
        if not ops:
            raise ContextBridgeError(
                ErrorCode.NO_CHANGES, f"The context already matches version {version_number}."
            )
        return self.commit(
            actor, project_id, base_version=head_number, ops=ops,
            message=f"Restore to v{version_number}", source_kind="restore",
        )  # fmt: skip

    def changes_since(self, actor: Actor, project_id: str, since_version: int) -> ChangesSince:
        """PLAN §10.5: "what changed while I was gone?" ``get_context``'s ``live`` carries
        conflicts and Git findings; this response is the content diff plus sessions only."""
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            since = ContextVersionRepository(session).get(project_id, since_version)
            if since is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, f"Version {since_version} not found.")
            head = ContextHeadRepository(session).get(project_id)
            head_number = head.head_number if head is not None else since_version
            since_content = ContextContent(**since.snapshot)
            head_content = SqlContentStore(session).load(project_id)
            sessions = [
                row
                for row in AgentSessionRepository(session).list_all(project_id)
                if row.started_at >= since.created_at
            ]
        result_diff = diff_content(
            since_content, head_content, from_version=since_version, to_version=head_number
        )
        return ChangesSince(
            since_version=since_version, to_version=head_number, diff=result_diff,
            sessions=[self._to_session_summary(row) for row in sessions],
        )  # fmt: skip

    def _write_version(
        self,
        session: Session,
        project_id: str,
        content: ContextContent,
        *,
        number: int,
        parent_number: int | None,
        content_hash_value: str,
        change_summary: dict[str, object],
        message: str | None,
        source_kind: SourceKind,
        session_id: str | None,
        actor: Actor,
        now: datetime,
    ) -> str:
        version_id = new_id("ver")
        token_estimate = estimate_tokens(canonical_json(content))
        latest_snapshot = GitSnapshotRepository(session).get_latest(project_id)
        session_count = len(AgentSessionRepository(session).list_all(project_id))
        content_quality = compute_content_score(content, now, session_count)
        ContextVersionRepository(session).add(
            project_id,
            ContextVersion(
                id=version_id,
                project_id=project_id,
                number=number,
                parent_number=parent_number,
                snapshot=content.model_dump(mode="json"),
                content_hash=content_hash_value,
                change_summary=change_summary,
                message=message,
                source_kind=source_kind,
                session_id=session_id,
                proposal_id=None,
                actor_user_id=actor.user_id if actor.kind == "user" else None,
                actor_token_id=actor.token_id,
                context_quality=content_quality,
                token_estimate=token_estimate,
                token_method="heuristic_v1",
                # The most recently synced HEAD, if any — "what commit was this saved against."
                # Editing content never triggers a git sync of its own (PLAN §21, R6).
                git_head_at_commit=latest_snapshot.head_sha
                if latest_snapshot is not None
                else None,
                created_at=now,
            ),
        )
        SqlContentStore(session).save(
            project_id,
            content,
            version_id=version_id,
            version_number=number,
            content_hash=content_hash_value,
            now=now,
        )
        return version_id

    def _to_version_meta(
        self, project: Project, version: ContextVersion, sessions_by_id: dict[str, AgentSession]
    ) -> VersionMeta:
        session_row = sessions_by_id.get(version.session_id) if version.session_id else None
        return VersionMeta(
            schema_version="1.0",
            project_id=version.project_id,
            project_name=project.name,
            project_slug=project.slug,
            version=version.number,
            parent_version=version.parent_number,
            created_at=version.created_at,
            source_kind=version.source_kind,  # type: ignore[arg-type]
            session_id=version.session_id,
            agent=session_row.agent if session_row is not None else None,  # type: ignore[arg-type]
            message=version.message,
            git_head_at_commit=version.git_head_at_commit,
            content_hash=version.content_hash,
            token_estimate=TokenEstimate(value=version.token_estimate, method=version.token_method),  # type: ignore[arg-type]
            context_quality=version.context_quality,
        )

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

    def list_audit_log(self, actor: Actor, project_id: str) -> list[AuditEntry]:
        """Owner-only (PLAN §14.1 "Audit"): the same visibility as project settings and tokens."""
        self._auth.authorize(actor, project_id, Action.ADMIN)
        with self._db.transaction() as session:
            rows = AuditLogRepository(session).list_for_project(project_id)
        return [
            AuditEntry(
                id=row.id,
                occurred_at=row.occurred_at,
                actor_kind=cast(Literal["user", "token", "system"], row.actor_kind),
                actor_user_id=row.actor_user_id,
                actor_token_id=row.actor_token_id,
                project_id=row.project_id,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                request_id=row.request_id,
                ip=row.ip,
                user_agent=row.user_agent,
            )
            for row in rows
        ]

    def delete_project(self, actor: Actor, project_id: str) -> None:
        """Deletes a project and, through ON DELETE CASCADE, everything it owns (PLAN §6.1).
        Audit entries survive with ``project_id`` set to NULL (PLAN §19 Phase 16 acceptance 3)."""
        self._auth.authorize(actor, project_id, Action.ADMIN)
        now = self._clock.now()
        with self._db.transaction() as session:
            if not ProjectRepository(session).delete(project_id):
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            self._audit(
                session,
                None,
                actor,
                "project.deleted",
                now,
                entity_type="project",
                entity_id=project_id,
            )

    # ------------------------------------------------------------------ sessions

    def create_session(
        self, actor: Actor, project_id: str, request: SessionCreateRequest
    ) -> SessionSummary:
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        now = self._clock.now()
        row = AgentSession(
            id=new_id("ses"),
            project_id=project_id,
            agent=request.agent,
            agent_detail=request.agent_detail,
            label=request.label,
            origin=request.origin,
            started_at=request.started_at or now,
            ended_at=None,
            summary=request.summary,
            created_by_user_id=actor.user_id,
            created_at=now,
        )
        with self._db.transaction() as session:
            AgentSessionRepository(session).add(project_id, row)
        return self._to_session_summary(row)

    def update_session(
        self, actor: Actor, project_id: str, session_id: str, request: SessionUpdateRequest
    ) -> SessionSummary:
        self._auth.authorize(actor, project_id, Action.PROPOSE)
        fields_set = request.model_fields_set
        with self._db.transaction() as session:
            row = AgentSessionRepository(session).get(project_id, session_id)
            if row is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Session not found.")
            if "label" in fields_set and request.label is not None:
                row.label = request.label
            if "agent_detail" in fields_set:
                row.agent_detail = request.agent_detail
            if "ended_at" in fields_set:
                if request.ended_at is not None and request.ended_at < row.started_at:
                    raise ContextBridgeError(
                        ErrorCode.VALIDATION_ERROR, "ended_at must not be earlier than started_at."
                    )
                row.ended_at = request.ended_at
            if "summary" in fields_set:
                row.summary = request.summary
            summary = self._to_session_summary(row)
        return summary

    def list_sessions(self, actor: Actor, project_id: str) -> list[SessionSummary]:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            rows = AgentSessionRepository(session).list_all(project_id)
        return [self._to_session_summary(row) for row in rows]

    def _to_session_summary(self, row: AgentSession) -> SessionSummary:
        return SessionSummary(
            id=row.id,
            agent=row.agent,  # type: ignore[arg-type]
            agent_detail=row.agent_detail,
            label=row.label,
            origin=row.origin,  # type: ignore[arg-type]
            started_at=row.started_at,
            ended_at=row.ended_at,
            summary=row.summary,
        )

    def _to_conflict_summary(
        self, row: Conflict, sessions_by_id: dict[str, AgentSession]
    ) -> ConflictSummary:
        session_row = sessions_by_id.get(row.session_id) if row.session_id else None
        return ConflictSummary(
            id=row.id,
            kind=row.kind,  # type: ignore[arg-type]
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            entity_key=row.entity_key,
            existing_value=row.existing_value,
            incoming_value=row.incoming_value,
            incoming_evidence=row.incoming_evidence,
            source_agent=session_row.agent if session_row is not None else None,  # type: ignore[arg-type]
            detected_at_version=row.detected_at_version,
        )
