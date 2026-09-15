"""SQLAlchemy models for every PLAN §6 table used in MVP-1, MVP-2 and Final Polish. Amendments are
in ADR-015.

Conventions (§6.1):
- ids are prefixed ULIDs generated in the core, never by the database;
- enums are ``VARCHAR`` plus ``CHECK (col IN (...))``, with the values taken from the schema
  ``Literal`` types where one exists, so the database and the Pydantic schema cannot drift;
- JSON is never queried in SQL;
- every reference from one project-owned row to another is a composite foreign key
  ``(project_id, x_id) -> (project_id, id)``, so a row can never point into another project.

The models have no relationships: repositories query explicitly, always filtered by project_id.
"""

from datetime import datetime
from typing import Any, Final, get_args

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from contextbridge_core.infra.db.types import JSONDocument, UTCDateTime, one_of
from contextbridge_core.schema.auth import Role, TokenPermission
from contextbridge_core.schema.primitives import (
    AgentKind,
    ConflictKind,
    HandoffTarget,
    Priority,
    SourceKind,
    TaskStatus,
    TokenMethod,
)

NAMING_CONVENTION: Final = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

PRIORITIES: Final = get_args(Priority)
AGENTS: Final = get_args(AgentKind)
SOURCE_KINDS: Final = get_args(SourceKind)
TOKEN_METHODS: Final = get_args(TokenMethod)
NOTE_KINDS: Final = ("requirement", "constraint", "current_state", "next_action", "preference")
NOTE_CATEGORIES: Final = (
    # requirements
    "functional",
    "non_functional",
    # constraints
    "security",
    "performance",
    "compliance",
    "technical",
    "business",
    "other",
)
TECH_CATEGORIES: Final = (
    "language",
    "framework",
    "database",
    "infrastructure",
    "library",
    "tool",
    "service",
    "other",
)
NOT_ARCHIVED: Final = "archived_at IS NULL"


def _where(condition: str) -> dict[str, Any]:
    """A partial-index condition for both dialects (§6.1)."""
    return {"sqlite_where": text(condition), "postgresql_where": text(condition)}


def _session_fk(column: str) -> ForeignKeyConstraint:
    """Composite reference to an agent session of the same project.

    NO ACTION (not SET NULL): SET NULL on a composite key would also null ``project_id``.
    """
    return ForeignKeyConstraint(
        ["project_id", column], ["agent_sessions.project_id", "agent_sessions.id"]
    )


def _task_fk(column: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["project_id", column], ["tasks.project_id", "tasks.id"])


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# ============================================================================ identity and access


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(100))
    is_local_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count"),
        # At most one local owner.
        Index(
            "uq_users_one_local_owner", "is_local_owner", unique=True, **_where("is_local_owner")
        ),
    )


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    client_kind: Mapped[str] = mapped_column(String(8))
    scope_project_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    permission: Mapped[str] = mapped_column(String(8))
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        one_of("client_kind", ("cli", "mcp", "other")),
        one_of("permission", get_args(TokenPermission)),
        # MCP tokens must be scoped to one project and can never write or administer (§18.4).
        CheckConstraint("client_kind <> 'mcp' OR scope_project_id IS NOT NULL", name="mcp_scoped"),
        CheckConstraint(
            "client_kind <> 'mcp' OR permission IN ('read', 'propose')", name="mcp_permission"
        ),
    )


class RefreshToken(Base):
    """Cloud password sign-in only (PLAN §18.3, §19 Phase 16). ``family_id`` chains every token
    minted by rotating the same login, so reuse of an already-rotated token can revoke the whole
    chain (acceptance 2)."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())


class LoginLink(Base):
    __tablename__ = "login_links"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="RESTRICT"))
    slug: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(120))
    repo_path: Mapped[str | None] = mapped_column(String(1024))
    repo_remote_url: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(10), default="active")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    # projects <-> handoffs is a cycle, so this key is added after both tables exist.
    published_handoff_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("handoffs.id", ondelete="SET NULL", use_alter=True)
    )
    last_activity_at: Mapped[datetime] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        UniqueConstraint("owner_id", "slug"),
        one_of("status", ("active", "archived")),
    )


class ProjectMember(Base):
    __tablename__ = "project_members"

    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(8))
    added_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        one_of("role", get_args(Role)),
        # Exactly one owner per project.
        Index(
            "uq_project_members_one_owner", "project_id", unique=True, **_where("role = 'owner'")
        ),
    )


# ============================================================================ context state


class ProjectRow:
    """Columns of every table whose rows belong to one project and have their own id."""

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE")
    )


class ContextHead(Base):
    __tablename__ = "context_heads"

    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    head_number: Mapped[int] = mapped_column(Integer)  # the optimistic-lock value
    head_version_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("context_versions.id", use_alter=True)
    )
    description: Mapped[str] = mapped_column(Text)
    goal: Mapped[str] = mapped_column(Text)
    architecture: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    environment: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    field_provenance: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (CheckConstraint("head_number >= 1", name="head_number"),)


class ContextVersion(ProjectRow, Base):
    """Immutable history. The repository exposes no update or delete (invariant I6)."""

    __tablename__ = "context_versions"

    number: Mapped[int] = mapped_column(Integer)
    parent_number: Mapped[int | None] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    change_summary: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    message: Mapped[str | None] = mapped_column(String(500))
    source_kind: Mapped[str] = mapped_column(String(20))
    session_id: Mapped[str | None] = mapped_column(String(32))
    proposal_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("proposals.id", ondelete="SET NULL")
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    actor_token_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("api_tokens.id", ondelete="SET NULL")
    )
    context_quality: Mapped[int] = mapped_column(SmallInteger)
    token_estimate: Mapped[int] = mapped_column(Integer)
    token_method: Mapped[str] = mapped_column(String(24))
    git_head_at_commit: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        CheckConstraint("number >= 1", name="number"),
        CheckConstraint(
            "(number = 1) = (parent_number IS NULL)"
            " AND (parent_number IS NULL OR parent_number < number)",
            name="parent_number",
        ),
        CheckConstraint("context_quality BETWEEN 0 AND 100", name="context_quality"),
        CheckConstraint("token_estimate >= 0", name="token_estimate"),
        one_of("source_kind", SOURCE_KINDS),
        one_of("token_method", TOKEN_METHODS),
        _session_fk("session_id"),
        Index(None, "project_id", "created_at"),
    )


class AgentSession(ProjectRow, Base):
    __tablename__ = "agent_sessions"

    agent: Mapped[str] = mapped_column(String(16))
    agent_detail: Mapped[str | None] = mapped_column(String(100))
    label: Mapped[str] = mapped_column(String(200))
    origin: Mapped[str] = mapped_column(String(8))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    summary: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        UniqueConstraint("project_id", "id"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ended_at"),
        one_of("agent", AGENTS),
        one_of("origin", ("import", "mcp", "manual")),
        Index(None, "project_id", "started_at"),
    )


class ItemColumns(ProjectRow):
    """The ITEM column set (§6.3), shared by the seven context item tables."""

    priority: Mapped[str] = mapped_column(String(8))
    priority_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_in_version: Mapped[int] = mapped_column(Integer)
    updated_in_version: Mapped[int] = mapped_column(Integer)
    source_kind: Mapped[str] = mapped_column(String(20))
    source_session_id: Mapped[str | None] = mapped_column(String(32))
    source_agent: Mapped[str | None] = mapped_column(String(16))
    evidence: Mapped[str | None] = mapped_column(String(280))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime())
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    archived_in_version: Mapped[int | None] = mapped_column(Integer)


def _item_constraints() -> tuple[Any, ...]:
    """Constraints every item table has (§6.3)."""
    return (
        UniqueConstraint("project_id", "id"),
        CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name="versions",
        ),
        CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)", name="archived_pair"
        ),
        one_of("priority", PRIORITIES),
        one_of("source_kind", SOURCE_KINDS),
        one_of("source_agent", AGENTS),
        _session_fk("source_session_id"),
    )


class Task(ItemColumns, Base):
    __tablename__ = "tasks"

    title: Mapped[str] = mapped_column(String(200))
    title_norm: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8))
    blocked_reason: Mapped[str | None] = mapped_column(String(500))
    status_changed_at: Mapped[datetime] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    related_files: Mapped[list[str]] = mapped_column(JSONDocument)
    sort_order: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        *_item_constraints(),
        one_of("status", get_args(TaskStatus)),
        CheckConstraint("(status = 'done') = (completed_at IS NOT NULL)", name="completed_at"),
        CheckConstraint(
            "(status = 'blocked') = (blocked_reason IS NOT NULL)", name="blocked_reason"
        ),
        Index("ix_tasks_open_by_status", "project_id", "status", **_where(NOT_ARCHIVED)),
    )


class Decision(ItemColumns, Base):
    __tablename__ = "decisions"

    key: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(500))
    value_norm: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(Text)
    alternatives: Mapped[list[str]] = mapped_column(JSONDocument)
    status: Mapped[str] = mapped_column(String(10))
    supersedes_id: Mapped[str | None] = mapped_column(String(32))
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        *_item_constraints(),
        one_of("status", ("active", "superseded", "reverted")),
        CheckConstraint("supersedes_id IS NULL OR supersedes_id <> id", name="supersedes_self"),
        ForeignKeyConstraint(
            ["project_id", "supersedes_id"], ["decisions.project_id", "decisions.id"]
        ),
        # Invariant I2: at most one active decision per key. The conflict model relies on it.
        Index(
            "uq_decisions_one_active_key",
            "project_id",
            "key",
            unique=True,
            **_where(f"status = 'active' AND {NOT_ARCHIVED}"),
        ),
        Index(None, "project_id", "status"),
    )


class FailedAttempt(ItemColumns, Base):
    __tablename__ = "failed_attempts"

    attempt: Mapped[str] = mapped_column(String(500))
    attempt_norm: Mapped[str] = mapped_column(String(500))
    outcome: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str | None] = mapped_column(String(500))
    do_not_repeat: Mapped[bool] = mapped_column(Boolean, default=True)
    related_task_id: Mapped[str | None] = mapped_column(String(32))
    related_decision_key: Mapped[str | None] = mapped_column(String(64))
    attempted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    __table_args__ = (
        *_item_constraints(),
        one_of("outcome", ("rejected", "failed", "abandoned")),
        _task_fk("related_task_id"),
        Index(
            "ix_failed_attempts_do_not_repeat",
            "project_id",
            "do_not_repeat",
            **_where(NOT_ARCHIVED),
        ),
    )


class Bug(ItemColumns, Base):
    __tablename__ = "bugs"

    title: Mapped[str] = mapped_column(String(200))
    title_norm: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(8))
    reproduction: Mapped[str | None] = mapped_column(Text)
    related_files: Mapped[list[str]] = mapped_column(JSONDocument)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    __table_args__ = (
        *_item_constraints(),
        one_of("severity", PRIORITIES),
        one_of("status", ("open", "resolved", "wontfix")),
        CheckConstraint("(status = 'open') = (resolved_at IS NULL)", name="resolved_at"),
        Index("ix_bugs_open_by_status", "project_id", "status", "severity", **_where(NOT_ARCHIVED)),
    )


class ContextNote(ItemColumns, Base):
    """Simple text facts: requirements, constraints, current state, next actions, preferences."""

    __tablename__ = "context_notes"

    kind: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(String(1000))
    text_norm: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(8))
    category: Mapped[str | None] = mapped_column(String(16))
    related_task_id: Mapped[str | None] = mapped_column(String(32))
    sort_order: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        *_item_constraints(),
        one_of("kind", NOTE_KINDS),
        one_of("status", ("active", "met", "dropped")),
        one_of("category", NOTE_CATEGORIES),
        CheckConstraint("kind = 'requirement' OR status IN ('active', 'dropped')", name="met"),
        _task_fk("related_task_id"),
        Index(
            "ix_context_notes_open_by_kind", "project_id", "kind", "status", **_where(NOT_ARCHIVED)
        ),
    )


class TechStackItem(ItemColumns, Base):
    __tablename__ = "tech_stack_items"

    name: Mapped[str] = mapped_column(String(80))
    name_norm: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(16))
    version: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(String(300))

    __table_args__ = (
        *_item_constraints(),
        one_of("category", TECH_CATEGORIES),
        Index(
            "uq_tech_stack_items_name",
            "project_id",
            "name_norm",
            unique=True,
            **_where(NOT_ARCHIVED),
        ),
    )


class ProjectFile(ItemColumns, Base):
    """Path metadata only, never file contents. Git status lives in git_snapshots."""

    __tablename__ = "project_files"

    path: Mapped[str] = mapped_column(String(1024))
    purpose: Mapped[str | None] = mapped_column(String(500))
    related_task_ids: Mapped[list[str]] = mapped_column(JSONDocument)
    notes: Mapped[str | None] = mapped_column(String(1000))

    __table_args__ = (
        *_item_constraints(),
        Index("uq_project_files_path", "project_id", "path", unique=True, **_where(NOT_ARCHIVED)),
    )


# ============================================================================ ingestion


class Import(ProjectRow, Base):
    __tablename__ = "imports"

    session_id: Mapped[str | None] = mapped_column(String(32))
    source_kind: Mapped[str] = mapped_column(String(8))
    filename: Mapped[str | None] = mapped_column(String(255))
    raw_sha256: Mapped[str] = mapped_column(CHAR(64))
    raw_bytes: Mapped[int] = mapped_column(Integer)
    raw_token_estimate: Mapped[int] = mapped_column(Integer)
    clean_token_estimate: Mapped[int] = mapped_column(Integer)
    token_method: Mapped[str] = mapped_column(String(24))
    redaction_counts: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    injection_findings: Mapped[list[Any]] = mapped_column(JSONDocument)
    chunk_count: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    conversation_ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(10))
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))
    raw_retained: Mapped[bool] = mapped_column(Boolean, default=False)
    raw_text: Mapped[str | None] = mapped_column(Text)  # always stored redacted
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    __table_args__ = (
        CheckConstraint("raw_bytes BETWEEN 0 AND 2097152", name="raw_bytes"),
        CheckConstraint("raw_retained OR raw_text IS NULL", name="raw_text_retained"),
        one_of("source_kind", ("paste", "file", "mcp", "package")),
        one_of("token_method", TOKEN_METHODS),
        one_of("provider", ("heuristic", "anthropic", "openai_compatible")),
        one_of("status", ("queued", "processing", "proposed", "applied", "rejected", "failed")),
        _session_fk("session_id"),
        Index(None, "project_id", "created_at"),
        Index(None, "project_id", "raw_sha256"),
    )


class Proposal(ProjectRow, Base):
    __tablename__ = "proposals"

    import_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("imports.id", ondelete="SET NULL")
    )
    session_id: Mapped[str | None] = mapped_column(String(32))
    source_kind: Mapped[str] = mapped_column(String(12))
    base_version: Mapped[int] = mapped_column(Integer)
    extraction: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    changes: Mapped[list[Any]] = mapped_column(JSONDocument)
    counts: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    status: Mapped[str] = mapped_column(String(18))
    # context_versions <-> proposals is a cycle, so this key is added after both tables exist.
    applied_version_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("context_versions.id", ondelete="SET NULL", use_alter=True)
    )
    decided_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        CheckConstraint("base_version >= 1", name="base_version"),
        one_of("source_kind", ("import", "mcp", "file_import")),
        one_of(
            "status",
            ("pending", "applied", "partially_applied", "rejected", "superseded", "expired"),
        ),
        _session_fk("session_id"),
        Index(None, "project_id", "status"),
    )


class Conflict(ProjectRow, Base):
    __tablename__ = "conflicts"

    kind: Mapped[str] = mapped_column(String(24))
    entity_type: Mapped[str] = mapped_column(String(16))  # values are defined in Phase 11
    entity_id: Mapped[str | None] = mapped_column(String(32))  # polymorphic: checked in the app
    entity_key: Mapped[str | None] = mapped_column(String(64))
    existing_value: Mapped[Any] = mapped_column(JSONDocument)
    incoming_value: Mapped[Any] = mapped_column(JSONDocument)
    incoming_evidence: Mapped[str | None] = mapped_column(String(280))
    fingerprint: Mapped[str] = mapped_column(CHAR(64))
    proposal_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("proposals.id", ondelete="SET NULL")
    )
    session_id: Mapped[str | None] = mapped_column(String(32))
    detected_at_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(18))
    resolution_note: Mapped[str | None] = mapped_column(String(500))
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_in_version: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    __table_args__ = (
        one_of("kind", get_args(ConflictKind)),
        one_of(
            "status", ("unresolved", "kept_existing", "accepted_incoming", "custom", "dismissed")
        ),
        CheckConstraint("(status = 'unresolved') = (resolved_at IS NULL)", name="resolved_at"),
        _session_fk("session_id"),
        Index(None, "project_id", "status"),
        # Re-importing the same chat must not create duplicate open conflicts.
        Index(
            "uq_conflicts_open_fingerprint",
            "project_id",
            "fingerprint",
            unique=True,
            **_where("status = 'unresolved'"),
        ),
    )


class Job(ProjectRow, Base):
    __tablename__ = "jobs"

    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    progress: Mapped[int] = mapped_column(SmallInteger, default=0)
    stage: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str | None] = mapped_column(String(300))
    result_ref: Mapped[str | None] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    __table_args__ = (
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress"),
        one_of("kind", ("import_extraction", "git_sync", "handoff")),
        one_of("status", ("queued", "running", "succeeded", "failed", "cancelled")),
        Index(None, "project_id", "created_at"),
        Index(None, "status"),
    )


class LlmInteraction(ProjectRow, Base):
    """Metadata only. Prompt and response bodies are never stored."""

    __tablename__ = "llm_interactions"

    import_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("imports.id", ondelete="SET NULL")
    )
    job_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("jobs.id", ondelete="SET NULL")
    )
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    purpose: Mapped[str] = mapped_column(String(16))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        one_of("purpose", ("extract_chunk", "reduce", "repair")),
        one_of("status", ("ok", "error", "invalid_output", "refused", "timeout")),
        Index(None, "project_id", "created_at"),
    )


# ============================================================================ git, handoff, audit


class GitSnapshot(ProjectRow, Base):
    __tablename__ = "git_snapshots"

    origin: Mapped[str] = mapped_column(String(10))
    branch: Mapped[str | None] = mapped_column(String(255))
    is_detached: Mapped[bool] = mapped_column(Boolean)
    head_sha: Mapped[str | None] = mapped_column(String(64))
    head_subject: Mapped[str | None] = mapped_column(String(300))
    upstream: Mapped[str | None] = mapped_column(String(255))
    ahead: Mapped[int | None] = mapped_column(Integer)
    behind: Mapped[int | None] = mapped_column(Integer)
    files: Mapped[list[Any]] = mapped_column(JSONDocument)
    recent_commits: Mapped[list[Any]] = mapped_column(JSONDocument)  # no author names or emails
    diff_stat: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    findings: Mapped[list[Any]] = mapped_column(JSONDocument)
    truncated: Mapped[bool] = mapped_column(Boolean)
    context_version_at_sync: Mapped[int] = mapped_column(Integer)
    taken_at: Mapped[datetime] = mapped_column(UTCDateTime())
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        one_of("origin", ("server", "cli_upload")),
        Index(None, "project_id", "taken_at"),
    )


class Handoff(ProjectRow, Base):
    __tablename__ = "handoffs"

    version_id: Mapped[str] = mapped_column(String(32), ForeignKey("context_versions.id"))
    git_snapshot_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("git_snapshots.id", ondelete="SET NULL")
    )
    source_agent: Mapped[str | None] = mapped_column(String(16))
    target: Mapped[str] = mapped_column(String(10))
    budget_tokens: Mapped[int | None] = mapped_column(Integer)
    content_markdown: Mapped[str] = mapped_column(Text)
    package: Mapped[dict[str, Any]] = mapped_column(JSONDocument)
    source_token_estimate: Mapped[int | None] = mapped_column(Integer)
    output_token_estimate: Mapped[int] = mapped_column(Integer)
    full_context_token_estimate: Mapped[int] = mapped_column(Integer)
    token_method: Mapped[str] = mapped_column(String(24))
    quality_score: Mapped[int] = mapped_column(SmallInteger)
    validation: Mapped[list[Any]] = mapped_column(JSONDocument)
    warnings_overridden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by_token_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("api_tokens.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime())

    __table_args__ = (
        CheckConstraint("quality_score BETWEEN 0 AND 100", name="quality_score"),
        one_of("target", get_args(HandoffTarget)),
        one_of("token_method", TOKEN_METHODS),
        one_of("source_agent", AGENTS),
        Index(None, "project_id", "created_at"),
    )


class AuditLog(Base):
    """Append-only. Survives project deletion (project_id is set to NULL)."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime())
    actor_kind: Mapped[str] = mapped_column(String(8))
    actor_user_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL")
    )
    actor_token_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("api_tokens.id", ondelete="SET NULL")
    )
    project_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(60))
    entity_type: Mapped[str | None] = mapped_column(String(20))
    entity_id: Mapped[str | None] = mapped_column(String(32))
    request_id: Mapped[str | None] = mapped_column(String(40))
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(200))
    # "metadata" is reserved on declarative classes, so the attribute has a trailing underscore.
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONDocument)

    __table_args__ = (
        one_of("actor_kind", ("user", "token", "system")),
        Index(None, "project_id", "occurred_at"),
        Index(None, "actor_user_id", "occurred_at"),
        Index(None, "action", "occurred_at"),
    )
