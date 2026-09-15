"""Live, non-versioned state returned alongside the content (PLAN §7.5).

Git state and sessions are deliberately NOT part of the versioned content: editing a file in the
repository must not create a new context version (PLAN §21, R6).
"""

from typing import Literal, Self

from pydantic import Field, JsonValue, NonNegativeInt, model_validator

from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.primitives import (
    AgentKind,
    CBModel,
    ConflictKind,
    GitSha,
    ItemId,
    RelPath,
    Text40,
    Text100,
    Text120,
    Text200,
    Text280,
    Text300,
    Text500,
    Text2000,
    UTCDateTime,
    expect_prefix,
)
from contextbridge_core.schema.snapshot import VersionMeta, check_hash


class SessionSummary(CBModel):
    id: ItemId
    agent: AgentKind
    agent_detail: Text100 | None = None
    label: Text200
    origin: Literal["import", "mcp", "manual"]
    started_at: UTCDateTime
    ended_at: UTCDateTime | None = None
    summary: Text2000 | None = None
    versions: list[int] = Field(default_factory=list, max_length=1000)
    items_added: NonNegativeInt = 0
    items_updated: NonNegativeInt = 0

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.id, "ses", "id")
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at must not be earlier than started_at")
        if any(version < 1 for version in self.versions):
            raise ValueError("versions must be >= 1")
        return self


class ConflictSummary(CBModel):
    id: ItemId
    kind: ConflictKind
    entity_type: Text40
    entity_id: ItemId | None = None
    entity_key: Text120 | None = None
    existing_value: JsonValue
    incoming_value: JsonValue
    incoming_evidence: Text280 | None = None
    source_agent: AgentKind | None = None
    detected_at_version: int = Field(ge=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.id, "cfl", "id")
        return self


GitFindingCode = Literal[
    "DONE_TASK_UNCOMMITTED",
    "UNTRACKED_CHANGES_NOT_IN_CONTEXT",
    "BRANCH_CHANGED",
    "COMMITS_SINCE_CONTEXT",
    "COMMIT_REFERENCES_TASK",
    "RELATED_FILE_MISSING",
    "REPO_UNAVAILABLE",
]
# git status --porcelain=v2 XY codes.
GitStatusCode = Literal[".", "M", "T", "A", "D", "R", "C", "U", "?", "!"]


class GitFinding(CBModel):
    code: GitFindingCode
    severity: Literal["info", "warning", "error"]
    message: Text500
    paths: list[RelPath] = Field(default_factory=list, max_length=200)
    related_item_ids: list[ItemId] = Field(default_factory=list, max_length=50)


class GitFileState(CBModel):
    path: RelPath
    index: GitStatusCode
    worktree: GitStatusCode


class CommitSummary(CBModel):
    sha: GitSha
    subject: Text300
    author_date: UTCDateTime


class GitCounts(CBModel):
    staged: NonNegativeInt = 0
    unstaged: NonNegativeInt = 0
    untracked: NonNegativeInt = 0
    conflicted: NonNegativeInt = 0


class GitStateSummary(CBModel):
    snapshot_id: ItemId
    taken_at: UTCDateTime
    origin: Literal["server", "cli_upload"]
    branch: Text200 | None = None
    is_detached: bool = False
    head_sha: GitSha | None = None
    head_subject: Text300 | None = None
    ahead: NonNegativeInt | None = None
    behind: NonNegativeInt | None = None
    counts: GitCounts = Field(default_factory=GitCounts)
    changed_files: list[GitFileState] = Field(default_factory=list, max_length=200)
    recent_commits: list[CommitSummary] = Field(default_factory=list, max_length=10)
    findings: list[GitFinding] = Field(default_factory=list, max_length=200)
    is_stale: bool = False

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.snapshot_id, "gsn", "snapshot_id")
        return self


class GitCommitUpload(CBModel):
    """Like ``CommitSummary``, plus the per-commit changed-file list ``COMMIT_REFERENCES_TASK``
    and friends use — kept as its own upload-only type rather than adding ``files`` to
    ``CommitSummary`` itself, which is also the read-side shape embedded in every
    ``GitStateSummary`` response and the OpenAPI schema the frontend generates types from."""

    sha: GitSha
    subject: Text300
    author_date: UTCDateTime
    files: list[RelPath] = Field(default_factory=list, max_length=50)


class GitSnapshotUpload(CBModel):
    """What ``cb git sync`` posts to ``POST /projects/{pid}/git/snapshots`` in cloud mode (PLAN
    §19 Phase 19, §11.2, R3): the CLI runs `git` locally (the server never can — it has no access
    to a laptop's filesystem) and uploads the same facts ``GitRunner.sync`` would have collected
    server-side in local mode. Deliberately carries no ``findings`` field: PLAN §11.2 is explicit
    that "the server validates sizes and paths and computes findings itself, so an upload can
    never inject findings" — the size caps below match ``GitRunner``'s own (`_MAX_FILES` /
    `_MAX_COMMITS` / `_MAX_COMMIT_FILES`), not the smaller list already trimmed into a rendered
    ``GitStateSummary``.
    """

    branch: Text200 | None = None
    is_detached: bool = False
    head_sha: GitSha | None = None
    head_subject: Text300 | None = None
    upstream: Text200 | None = None
    ahead: NonNegativeInt | None = None
    behind: NonNegativeInt | None = None
    files: list[GitFileState] = Field(default_factory=list, max_length=2000)
    recent_commits: list[GitCommitUpload] = Field(default_factory=list, max_length=20)
    commits_since_count: NonNegativeInt | None = None
    truncated: bool = False


QualityDimensionName = Literal[
    "goal_clarity",
    "current_state",
    "tasks",
    "next_action",
    "decisions",
    "failure_memory",
    "git_consistency",
]


class QualityDimension(CBModel):
    name: QualityDimensionName
    weight: int = Field(ge=0, le=100)
    score: int = Field(ge=0, le=100)
    reasons: list[Text500] = Field(default_factory=list, max_length=20)


class QualityReport(CBModel):
    score: int = Field(ge=0, le=100)
    content_score: int = Field(ge=0, le=100)
    penalty: NonNegativeInt = 0
    dimensions: list[QualityDimension] = Field(default_factory=list, max_length=7)


class LiveState(CBModel):
    current_task_id: ItemId | None = None
    sessions: list[SessionSummary] = Field(default_factory=list, max_length=50)
    last_agent: AgentKind | None = None
    open_conflicts: list[ConflictSummary] = Field(default_factory=list, max_length=500)
    pending_proposals: NonNegativeInt = 0
    git: GitStateSummary | None = None
    quality: QualityReport
    computed_at: UTCDateTime


class ProjectContext(CBModel):
    """The canonical object returned by ``GET /context`` and MCP: knowledge plus live state."""

    meta: VersionMeta
    content: ContextContent
    live: LiveState

    @model_validator(mode="after")
    def _check(self) -> Self:
        check_hash(self.meta, self.content)
        current = self.live.current_task_id
        if current is not None:
            active_ids = {task.id for task in self.content.tasks if task.status == "active"}
            if current not in active_ids:
                raise ValueError(f"live.current_task_id {current} is not an active task")
        return self
