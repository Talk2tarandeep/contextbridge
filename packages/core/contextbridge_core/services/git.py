"""``GitService``: sync a repository and read the latest Git state (PLAN §11.2, §14.1).

``compute_git_state`` is a plain function, not a method, so ``ContextService.get_context`` can call
it directly to build ``live.git`` without going through this service object — nesting a second
``Database.transaction()`` inside ``ContextService``'s own would deadlock SQLite (only one writer
transaction at a time; this bit us once already, see ``tests/helpers.py``'s note on ``authorize``).
Both call sites therefore open their own short, non-nested transaction.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from contextbridge_core.domain.authz import Action
from contextbridge_core.domain.git_findings import build_state_summary
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.ids import new_id
from contextbridge_core.infra.db.content_store import SqlContentStore
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import GitSnapshot, Project
from contextbridge_core.infra.db.repositories import (
    ContextHeadRepository,
    ContextVersionRepository,
    GitSnapshotRepository,
    ProjectRepository,
)
from contextbridge_core.infra.git import GitRunner
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.items import ImportantFile
from contextbridge_core.schema.live import GitSnapshotUpload, GitStateSummary
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.interfaces import Clock, EventPublisher, RateLimiter

SNAPSHOT_RETENTION: int = 50
SYNC_RATE_LIMIT_WINDOW = timedelta(seconds=10)


@dataclass(frozen=True)
class _ReadContext:
    project: Project
    snapshot: GitSnapshot | None
    current_head_version: int


def _read_context(database: Database, project_id: str) -> _ReadContext | None:
    with database.transaction() as session:
        project = ProjectRepository(session).get(project_id)
        if project is None:
            return None
        snapshot = GitSnapshotRepository(session).get_latest(project_id)
        head = ContextHeadRepository(session).get(project_id)
        current_head_version = head.head_number if head is not None else 1
    return _ReadContext(
        project=project, snapshot=snapshot, current_head_version=current_head_version
    )


def _missing_important_file_paths(
    repo_path: str | None, content_important_files: list[ImportantFile]
) -> frozenset[str]:
    if not repo_path:
        return frozenset()
    root = Path(repo_path)
    if not root.is_dir():
        return frozenset()
    return frozenset(f.path for f in content_important_files if not (root / f.path).exists())


def compute_git_state(
    database: Database, project_id: str, content: ContextContent, now: datetime
) -> GitStateSummary | None:
    """Read-only: the latest stored snapshot's facts, with findings recomputed against ``content``
    as it is right now. Returns ``None`` if no sync has ever been taken."""
    ctx = _read_context(database, project_id)
    if ctx is None or ctx.snapshot is None:
        return None
    snapshot = ctx.snapshot
    missing = _missing_important_file_paths(ctx.project.repo_path, content.important_files)
    return build_state_summary(
        snapshot_id=snapshot.id,
        taken_at=snapshot.taken_at,
        origin=snapshot.origin,  # type: ignore[arg-type]
        branch=snapshot.branch,
        is_detached=snapshot.is_detached,
        head_sha=snapshot.head_sha,
        head_subject=snapshot.head_subject,
        ahead=snapshot.ahead,
        behind=snapshot.behind,
        files_json=snapshot.files,
        recent_commits_json=snapshot.recent_commits,
        context_version_at_sync=snapshot.context_version_at_sync,
        now=now,
        current_head_version=ctx.current_head_version,
        content=content,
        missing_important_file_paths=missing,
        previous_branch=None,  # this IS the latest snapshot; there's nothing "previous" to diff
        commits_since_count=None,  # not re-derived on every read; only meaningful at sync time
        # COMMITS_SINCE_CONTEXT / COMMIT_REFERENCES_TASK are sync-time-only findings.
        git_head_at_commit=None,
    )


@dataclass(frozen=True)
class _Facts:
    """The one shape both ``sync`` (from ``GitRunner``, server-side) and ``record_snapshot``
    (from an uploaded ``GitSnapshotUpload``, cloud mode) reduce to before storage — the point past
    which the two code paths are identical (PLAN R2's "single writer" spirit, applied to Git
    snapshots the same way ``ContextService.commit`` is the single writer for context versions)."""

    branch: str | None
    is_detached: bool
    head_sha: str | None
    head_subject: str | None
    upstream: str | None
    ahead: int | None
    behind: int | None
    files_json: list[dict[str, Any]]
    recent_commits_json: list[dict[str, Any]]
    commits_since_count: int | None
    truncated: bool
    # Stored for the row's own record but never read back by anything today (not
    # `build_state_summary`, no API field, no frontend use) — real for a local `sync`, since
    # `GitRunner` already computes it for free; a zeroed placeholder for a cloud snapshot upload,
    # not worth adding to that wire format for a value nothing reads.
    diff_stat: dict[str, int]


class GitService:
    def __init__(
        self,
        database: Database,
        auth: AuthService,
        clock: Clock,
        runner: GitRunner,
        limiter: RateLimiter,
        events: EventPublisher,
        *,
        mode: Literal["local", "cloud"] = "local",
    ) -> None:
        self._db = database
        self._auth = auth
        self._clock = clock
        self._runner = runner
        self._limiter = limiter
        self._events = events
        self._mode = mode

    def get_git_state(self, actor: Actor, project_id: str) -> GitStateSummary | None:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            content = SqlContentStore(session).load(project_id)
        return compute_git_state(self._db, project_id, content, self._clock.now())

    def _check_rate_limit(self, project_id: str) -> None:
        decision = self._limiter.hit(
            f"git_sync:{project_id}", limit=1, window=SYNC_RATE_LIMIT_WINDOW
        )
        if not decision.allowed:
            raise ContextBridgeError(
                ErrorCode.RATE_LIMITED,
                "Git sync is limited to once every 10 seconds per project.",
                retry_after_seconds=decision.retry_after_seconds,
            )

    def _store_and_summarize(
        self,
        actor: Actor,
        project_id: str,
        facts: _Facts,
        origin: Literal["server", "cli_upload"],
        *,
        repo_path_for_missing_files: str | None,
    ) -> GitStateSummary:
        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            if project is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            previous = GitSnapshotRepository(session).get_latest(project_id)
            head = ContextHeadRepository(session).get(project_id)
            current_head_version = head.head_number if head is not None else 1
            version = (
                ContextVersionRepository(session).get(project_id, current_head_version)
                if head is not None
                else None
            )
            git_head_at_commit = version.git_head_at_commit if version is not None else None
            content = SqlContentStore(session).load(project_id)

            now = self._clock.now()
            snapshot_id = new_id("gsn")
            GitSnapshotRepository(session).add(
                project_id,
                GitSnapshot(
                    id=snapshot_id,
                    project_id=project_id,
                    origin=origin,
                    branch=facts.branch,
                    is_detached=facts.is_detached,
                    head_sha=facts.head_sha,
                    head_subject=facts.head_subject,
                    upstream=facts.upstream,
                    ahead=facts.ahead,
                    behind=facts.behind,
                    files=facts.files_json,
                    recent_commits=facts.recent_commits_json,
                    diff_stat=facts.diff_stat,
                    findings=[],  # frozen findings are not consumed; GET recomputes them live
                    truncated=facts.truncated,
                    context_version_at_sync=current_head_version,
                    taken_at=now,
                    created_by_user_id=actor.user_id,
                ),
            )
            GitSnapshotRepository(session).prune_old(project_id, keep=SNAPSHOT_RETENTION)

        missing = _missing_important_file_paths(
            repo_path_for_missing_files, content.important_files
        )
        summary = build_state_summary(
            snapshot_id=snapshot_id,
            taken_at=now,
            origin=origin,
            branch=facts.branch,
            is_detached=facts.is_detached,
            head_sha=facts.head_sha,
            head_subject=facts.head_subject,
            ahead=facts.ahead,
            behind=facts.behind,
            files_json=facts.files_json,
            recent_commits_json=facts.recent_commits_json,
            context_version_at_sync=current_head_version,
            now=now,
            current_head_version=current_head_version,
            content=content,
            missing_important_file_paths=missing,
            previous_branch=previous.branch if previous is not None else None,
            commits_since_count=facts.commits_since_count,
            git_head_at_commit=git_head_at_commit,
        )
        self._events.publish(
            project_id=project_id,
            event="git.synced",
            data=summary.model_dump(mode="json"),
        )
        return summary

    def sync(self, actor: Actor, project_id: str) -> GitStateSummary:
        """Local mode only: the server runs `git` itself on ``project.repo_path``. PLAN §19 Phase
        19 acceptance (3): a cloud deployment must never run `git` server-side at all — checked
        before authorization so this can never even confirm whether the project exists, matching
        ``sync``'s own "reveal nothing extra" posture for every other early-exit path here."""
        if self._mode == "cloud":
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR,
                "Cloud mode never runs Git server-side; use the CLI's snapshot upload instead "
                "(cb git sync).",
            )
        self._auth.authorize(actor, project_id, Action.WRITE)
        self._check_rate_limit(project_id)

        with self._db.transaction() as session:
            project = ProjectRepository(session).get(project_id)
            if project is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Project not found.")
            if not project.repo_path:
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR,
                    "This project has no repository path configured.",
                )
            repo_path = project.repo_path
            head = ContextHeadRepository(session).get(project_id)
            current_head_version = head.head_number if head is not None else 1
            version = (
                ContextVersionRepository(session).get(project_id, current_head_version)
                if head is not None
                else None
            )
            git_head_at_commit = version.git_head_at_commit if version is not None else None

        # The subprocess call can take up to 10s; it must never run inside an open transaction
        # (SQLite allows one writer at a time, and this would block every other request).
        raw = self._runner.sync(repo_path, since_sha=git_head_at_commit)

        files_json = [{"path": f.path, "index": f.index, "worktree": f.worktree} for f in raw.files]
        recent_commits_json = [
            {
                "sha": c.sha,
                "subject": c.subject[:300],
                "author_date": c.author_date,
                "files": c.files,
            }
            for c in raw.recent_commits
        ]
        facts = _Facts(
            branch=raw.branch,
            is_detached=raw.is_detached,
            head_sha=raw.head_sha,
            head_subject=raw.head_subject,
            upstream=raw.upstream,
            ahead=raw.ahead,
            behind=raw.behind,
            files_json=files_json,
            recent_commits_json=recent_commits_json,
            commits_since_count=raw.commits_since_count,
            truncated=raw.truncated,
            diff_stat={
                "files": raw.diff_stat[0],
                "insertions": raw.diff_stat[1],
                "deletions": raw.diff_stat[2],
            },
        )
        return self._store_and_summarize(
            actor, project_id, facts, origin="server", repo_path_for_missing_files=repo_path
        )

    def record_snapshot(
        self, actor: Actor, project_id: str, upload: GitSnapshotUpload
    ) -> GitStateSummary:
        """Cloud mode only: the CLI already ran `git` locally (``git_snapshot.collect_snapshot``)
        and uploaded the facts — the server never runs `git` itself here, and ``project.repo_path``
        (which names a path on someone's laptop, meaningless to the server) is never read (PLAN
        §19 Phase 19 acceptance 3, R3). Findings are still computed only from what this method
        itself derives below, exactly as ``sync`` does — an upload carries no ``findings`` field
        to trust in the first place (PLAN §11.2)."""
        self._auth.authorize(actor, project_id, Action.WRITE)
        self._check_rate_limit(project_id)

        files_json = [
            {"path": f.path, "index": f.index, "worktree": f.worktree} for f in upload.files
        ]
        recent_commits_json = [
            {
                "sha": c.sha,
                "subject": c.subject,
                "author_date": c.author_date.isoformat(),
                "files": c.files,
            }
            for c in upload.recent_commits
        ]
        facts = _Facts(
            branch=upload.branch,
            is_detached=upload.is_detached,
            head_sha=upload.head_sha,
            head_subject=upload.head_subject,
            upstream=upload.upstream,
            ahead=upload.ahead,
            behind=upload.behind,
            files_json=files_json,
            recent_commits_json=recent_commits_json,
            commits_since_count=upload.commits_since_count,
            truncated=upload.truncated,
            diff_stat={"files": 0, "insertions": 0, "deletions": 0},
        )
        # Cloud mode acceptance (PLAN §19 Phase 19, #3): `repo_path` names a path on the
        # developer's laptop and is never read server-side, not even for the missing-important-
        # file check `sync` uses locally — the CLI's own uploaded `files` are the only signal.
        return self._store_and_summarize(
            actor, project_id, facts, origin="cli_upload", repo_path_for_missing_files=None
        )
