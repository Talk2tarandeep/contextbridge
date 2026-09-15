"""Baseline: every PLAN §6 table used in MVP-1 and MVP-2 (ADR-015).

Revision ID: 0001
Revises:
Create Date: 2026-09-13 19:57:37.150275
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# These foreign keys close reference cycles (projects <-> handoffs, context_versions <-> proposals)
# or point at a table that is created later. SQLite has no ALTER TABLE ... ADD CONSTRAINT, so
# SQLAlchemy writes them inside CREATE TABLE there (SQLite accepts forward references). Other
# databases get them once every table exists.
_DEFERRED_FOREIGN_KEYS = (
    ("projects", "published_handoff_id", "handoffs", "SET NULL"),
    ("context_heads", "head_version_id", "context_versions", None),
    ("proposals", "applied_version_id", "context_versions", "SET NULL"),
)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("is_local_owner", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("failed_login_count", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.CheckConstraint("failed_login_count >= 0", name=op.f("ck_users_failed_login_count")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.create_index(
            "uq_users_one_local_owner",
            ["is_local_owner"],
            unique=True,
            sqlite_where=sa.text("is_local_owner"),
            postgresql_where=sa.text("is_local_owner"),
        )

    op.create_table(
        "login_links",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("code_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_login_links_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_links")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_login_links_code_hash")),
    )
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.String(length=32), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("repo_path", sa.String(length=1024), nullable=True),
        sa.Column("repo_remote_url", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column(
            "settings",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("published_handoff_id", sa.String(length=32), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'archived')", name=op.f("ck_projects_status")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_projects_owner_id_users"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["published_handoff_id"],
            ["handoffs.id"],
            name=op.f("fk_projects_published_handoff_id_handoffs"),
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        sa.UniqueConstraint("owner_id", "slug", name=op.f("uq_projects_owner_id_slug")),
    )
    op.create_table(
        "agent_sessions",
        sa.Column("agent", sa.String(length=16), nullable=False),
        sa.Column("agent_detail", sa.String(length=100), nullable=True),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("origin", sa.String(length=8), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_agent_sessions_agent"),
        ),
        sa.CheckConstraint(
            "origin IN ('import', 'mcp', 'manual')", name=op.f("ck_agent_sessions_origin")
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at", name=op.f("ck_agent_sessions_ended_at")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_agent_sessions_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_agent_sessions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_sessions")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_agent_sessions_project_id_id")),
    )
    with op.batch_alter_table("agent_sessions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_agent_sessions_project_id_started_at"),
            ["project_id", "started_at"],
            unique=False,
        )

    op.create_table(
        "api_tokens",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("client_kind", sa.String(length=8), nullable=False),
        sa.Column("scope_project_id", sa.String(length=32), nullable=True),
        sa.Column("permission", sa.String(length=8), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "client_kind <> 'mcp' OR permission IN ('read', 'propose')",
            name=op.f("ck_api_tokens_mcp_permission"),
        ),
        sa.CheckConstraint(
            "client_kind <> 'mcp' OR scope_project_id IS NOT NULL",
            name=op.f("ck_api_tokens_mcp_scoped"),
        ),
        sa.CheckConstraint(
            "client_kind IN ('cli', 'mcp', 'other')", name=op.f("ck_api_tokens_client_kind")
        ),
        sa.CheckConstraint(
            "permission IN ('read', 'propose', 'write', 'admin')",
            name=op.f("ck_api_tokens_permission"),
        ),
        sa.ForeignKeyConstraint(
            ["scope_project_id"],
            ["projects.id"],
            name=op.f("fk_api_tokens_scope_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_api_tokens_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_api_tokens_token_hash")),
    )
    with op.batch_alter_table("api_tokens", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_api_tokens_scope_project_id"), ["scope_project_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_api_tokens_user_id"), ["user_id"], unique=False)

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("family_id", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_refresh_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    with op.batch_alter_table("refresh_tokens", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_refresh_tokens_family_id"), ["family_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_refresh_tokens_user_id"), ["user_id"], unique=False)

    op.create_table(
        "context_heads",
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.Column("head_number", sa.Integer(), nullable=False),
        sa.Column("head_version_id", sa.String(length=32), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column(
            "architecture",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "environment",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "field_provenance",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("head_number >= 1", name=op.f("ck_context_heads_head_number")),
        sa.ForeignKeyConstraint(
            ["head_version_id"],
            ["context_versions.id"],
            name=op.f("fk_context_heads_head_version_id_context_versions"),
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_context_heads_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("project_id", name=op.f("pk_context_heads")),
    )
    op.create_table(
        "git_snapshots",
        sa.Column("origin", sa.String(length=10), nullable=False),
        sa.Column("branch", sa.String(length=255), nullable=True),
        sa.Column("is_detached", sa.Boolean(), nullable=False),
        sa.Column("head_sha", sa.String(length=64), nullable=True),
        sa.Column("head_subject", sa.String(length=300), nullable=True),
        sa.Column("upstream", sa.String(length=255), nullable=True),
        sa.Column("ahead", sa.Integer(), nullable=True),
        sa.Column("behind", sa.Integer(), nullable=True),
        sa.Column(
            "files",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "recent_commits",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "diff_stat",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "findings",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("truncated", sa.Boolean(), nullable=False),
        sa.Column("context_version_at_sync", sa.Integer(), nullable=False),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "origin IN ('server', 'cli_upload')", name=op.f("ck_git_snapshots_origin")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_git_snapshots_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_git_snapshots_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_git_snapshots")),
    )
    with op.batch_alter_table("git_snapshots", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_git_snapshots_project_id_taken_at"),
            ["project_id", "taken_at"],
            unique=False,
        )

    op.create_table(
        "jobs",
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("progress", sa.SmallInteger(), nullable=False),
        sa.Column("stage", sa.String(length=40), nullable=True),
        sa.Column("message", sa.String(length=300), nullable=True),
        sa.Column("result_ref", sa.String(length=32), nullable=True),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "kind IN ('import_extraction', 'git_sync', 'handoff')", name=op.f("ck_jobs_kind")
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name=op.f("ck_jobs_status"),
        ),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name=op.f("ck_jobs_progress")),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_jobs_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_jobs_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
    )
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_jobs_project_id_created_at"), ["project_id", "created_at"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_jobs_status"), ["status"], unique=False)

    op.create_table(
        "project_members",
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("role", sa.String(length=8), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('owner', 'editor', 'viewer')", name=op.f("ck_project_members_role")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_members_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_project_members_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("project_id", "user_id", name=op.f("pk_project_members")),
    )
    with op.batch_alter_table("project_members", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_project_members_user_id"), ["user_id"], unique=False)
        batch_op.create_index(
            "uq_project_members_one_owner",
            ["project_id"],
            unique=True,
            sqlite_where=sa.text("role = 'owner'"),
            postgresql_where=sa.text("role = 'owner'"),
        )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_kind", sa.String(length=8), nullable=False),
        sa.Column("actor_user_id", sa.String(length=32), nullable=True),
        sa.Column("actor_token_id", sa.String(length=32), nullable=True),
        sa.Column("project_id", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=True),
        sa.Column("entity_id", sa.String(length=32), nullable=True),
        sa.Column("request_id", sa.String(length=40), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
        sa.Column(
            "metadata",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_kind IN ('user', 'token', 'system')", name=op.f("ck_audit_logs_actor_kind")
        ),
        sa.ForeignKeyConstraint(
            ["actor_token_id"],
            ["api_tokens.id"],
            name=op.f("fk_audit_logs_actor_token_id_api_tokens"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_audit_logs_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_audit_logs_project_id_projects"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_audit_logs_action_occurred_at"), ["action", "occurred_at"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_audit_logs_actor_user_id_occurred_at"),
            ["actor_user_id", "occurred_at"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_audit_logs_project_id_occurred_at"),
            ["project_id", "occurred_at"],
            unique=False,
        )

    op.create_table(
        "bugs",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("title_norm", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("severity", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("reproduction", sa.Text(), nullable=True),
        sa.Column(
            "related_files",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "(status = 'open') = (resolved_at IS NULL)", name=op.f("ck_bugs_resolved_at")
        ),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')", name=op.f("ck_bugs_priority")
        ),
        sa.CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low')", name=op.f("ck_bugs_severity")
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_bugs_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_bugs_source_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'resolved', 'wontfix')", name=op.f("ck_bugs_status")
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_bugs_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_bugs_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_bugs_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_bugs_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bugs")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_bugs_project_id_id")),
    )
    with op.batch_alter_table("bugs", schema=None) as batch_op:
        batch_op.create_index(
            "ix_bugs_open_by_status",
            ["project_id", "status", "severity"],
            unique=False,
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.create_table(
        "decisions",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=500), nullable=False),
        sa.Column("value_norm", sa.String(length=200), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "alternatives",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("supersedes_id", sa.String(length=32), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')", name=op.f("ck_decisions_priority")
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_decisions_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_decisions_source_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'superseded', 'reverted')", name=op.f("ck_decisions_status")
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_decisions_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_decisions_versions"),
        ),
        sa.CheckConstraint(
            "supersedes_id IS NULL OR supersedes_id <> id",
            name=op.f("ck_decisions_supersedes_self"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_decisions_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "supersedes_id"],
            ["decisions.project_id", "decisions.id"],
            name=op.f("fk_decisions_project_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_decisions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_decisions_project_id_id")),
    )
    with op.batch_alter_table("decisions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_decisions_project_id_status"), ["project_id", "status"], unique=False
        )
        batch_op.create_index(
            "uq_decisions_one_active_key",
            ["project_id", "key"],
            unique=True,
            sqlite_where=sa.text("status = 'active' AND archived_at IS NULL"),
            postgresql_where=sa.text("status = 'active' AND archived_at IS NULL"),
        )

    op.create_table(
        "imports",
        sa.Column("session_id", sa.String(length=32), nullable=True),
        sa.Column("source_kind", sa.String(length=8), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("raw_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("raw_bytes", sa.Integer(), nullable=False),
        sa.Column("raw_token_estimate", sa.Integer(), nullable=False),
        sa.Column("clean_token_estimate", sa.Integer(), nullable=False),
        sa.Column("token_method", sa.String(length=24), nullable=False),
        sa.Column(
            "redaction_counts",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "injection_findings",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("conversation_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("raw_retained", sa.Boolean(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "provider IN ('heuristic', 'anthropic', 'openai_compatible')",
            name=op.f("ck_imports_provider"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('paste', 'file', 'mcp', 'package')",
            name=op.f("ck_imports_source_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'proposed', 'applied', 'rejected', 'failed')",
            name=op.f("ck_imports_status"),
        ),
        sa.CheckConstraint(
            "token_method IN ('heuristic_v1', 'tiktoken_cl100k', 'anthropic_count_tokens')",
            name=op.f("ck_imports_token_method"),
        ),
        sa.CheckConstraint("raw_bytes BETWEEN 0 AND 2097152", name=op.f("ck_imports_raw_bytes")),
        sa.CheckConstraint(
            "raw_retained OR raw_text IS NULL", name=op.f("ck_imports_raw_text_retained")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_imports_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_imports_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_imports_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_imports")),
    )
    with op.batch_alter_table("imports", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_imports_project_id_created_at"),
            ["project_id", "created_at"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_imports_project_id_raw_sha256"),
            ["project_id", "raw_sha256"],
            unique=False,
        )

    op.create_table(
        "project_files",
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("purpose", sa.String(length=500), nullable=True),
        sa.Column(
            "related_task_ids",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')",
            name=op.f("ck_project_files_priority"),
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_project_files_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_project_files_source_kind"),
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_project_files_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_project_files_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_project_files_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_files_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_files")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_project_files_project_id_id")),
    )
    with op.batch_alter_table("project_files", schema=None) as batch_op:
        batch_op.create_index(
            "uq_project_files_path",
            ["project_id", "path"],
            unique=True,
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.create_table(
        "tasks",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("title_norm", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("blocked_reason", sa.String(length=500), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "related_files",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "(status = 'blocked') = (blocked_reason IS NOT NULL)",
            name=op.f("ck_tasks_blocked_reason"),
        ),
        sa.CheckConstraint(
            "(status = 'done') = (completed_at IS NOT NULL)", name=op.f("ck_tasks_completed_at")
        ),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')", name=op.f("ck_tasks_priority")
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_tasks_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_tasks_source_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'blocked', 'done', 'dropped')",
            name=op.f("ck_tasks_status"),
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_tasks_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_tasks_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_tasks_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_tasks_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_tasks_project_id_id")),
    )
    with op.batch_alter_table("tasks", schema=None) as batch_op:
        batch_op.create_index(
            "ix_tasks_open_by_status",
            ["project_id", "status"],
            unique=False,
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.create_table(
        "tech_stack_items",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("name_norm", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=True),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "category IN ('language', 'framework', 'database', 'infrastructure', 'library', 'tool', 'service', 'other')",
            name=op.f("ck_tech_stack_items_category"),
        ),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')",
            name=op.f("ck_tech_stack_items_priority"),
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_tech_stack_items_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_tech_stack_items_source_kind"),
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_tech_stack_items_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_tech_stack_items_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_tech_stack_items_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_tech_stack_items_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tech_stack_items")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_tech_stack_items_project_id_id")),
    )
    with op.batch_alter_table("tech_stack_items", schema=None) as batch_op:
        batch_op.create_index(
            "uq_tech_stack_items_name",
            ["project_id", "name_norm"],
            unique=True,
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.create_table(
        "context_notes",
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("text", sa.String(length=1000), nullable=False),
        sa.Column("text_norm", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=True),
        sa.Column("related_task_id", sa.String(length=32), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "category IN ('functional', 'non_functional', 'security', 'performance', 'compliance', 'technical', 'business', 'other')",
            name=op.f("ck_context_notes_category"),
        ),
        sa.CheckConstraint(
            "kind = 'requirement' OR status IN ('active', 'dropped')",
            name=op.f("ck_context_notes_met"),
        ),
        sa.CheckConstraint(
            "kind IN ('requirement', 'constraint', 'current_state', 'next_action', 'preference')",
            name=op.f("ck_context_notes_kind"),
        ),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')",
            name=op.f("ck_context_notes_priority"),
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_context_notes_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_context_notes_source_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'met', 'dropped')", name=op.f("ck_context_notes_status")
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_context_notes_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_context_notes_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "related_task_id"],
            ["tasks.project_id", "tasks.id"],
            name=op.f("fk_context_notes_project_id_tasks"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_context_notes_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_context_notes_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_context_notes")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_context_notes_project_id_id")),
    )
    with op.batch_alter_table("context_notes", schema=None) as batch_op:
        batch_op.create_index(
            "ix_context_notes_open_by_kind",
            ["project_id", "kind", "status"],
            unique=False,
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.create_table(
        "failed_attempts",
        sa.Column("attempt", sa.String(length=500), nullable=False),
        sa.Column("attempt_norm", sa.String(length=500), nullable=False),
        sa.Column("outcome", sa.String(length=10), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("recommendation", sa.String(length=500), nullable=True),
        sa.Column("do_not_repeat", sa.Boolean(), nullable=False),
        sa.Column("related_task_id", sa.String(length=32), nullable=True),
        sa.Column("related_decision_key", sa.String(length=64), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("priority_locked", sa.Boolean(), nullable=False),
        sa.Column("created_in_version", sa.Integer(), nullable=False),
        sa.Column("updated_in_version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("source_session_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("evidence", sa.String(length=280), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_in_version", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('rejected', 'failed', 'abandoned')",
            name=op.f("ck_failed_attempts_outcome"),
        ),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')",
            name=op.f("ck_failed_attempts_priority"),
        ),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_failed_attempts_source_agent"),
        ),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_failed_attempts_source_kind"),
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_in_version IS NULL)",
            name=op.f("ck_failed_attempts_archived_pair"),
        ),
        sa.CheckConstraint(
            "created_in_version >= 1 AND updated_in_version >= created_in_version",
            name=op.f("ck_failed_attempts_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "related_task_id"],
            ["tasks.project_id", "tasks.id"],
            name=op.f("fk_failed_attempts_project_id_tasks"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_failed_attempts_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_failed_attempts_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_failed_attempts")),
        sa.UniqueConstraint("project_id", "id", name=op.f("uq_failed_attempts_project_id_id")),
    )
    with op.batch_alter_table("failed_attempts", schema=None) as batch_op:
        batch_op.create_index(
            "ix_failed_attempts_do_not_repeat",
            ["project_id", "do_not_repeat"],
            unique=False,
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.create_table(
        "llm_interactions",
        sa.Column("import_id", sa.String(length=32), nullable=True),
        sa.Column("job_id", sa.String(length=32), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("purpose", sa.String(length=16), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('extract_chunk', 'reduce', 'repair')",
            name=op.f("ck_llm_interactions_purpose"),
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'error', 'invalid_output', 'refused', 'timeout')",
            name=op.f("ck_llm_interactions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["import_id"],
            ["imports.id"],
            name=op.f("fk_llm_interactions_import_id_imports"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_llm_interactions_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_llm_interactions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_interactions")),
    )
    with op.batch_alter_table("llm_interactions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_llm_interactions_project_id_created_at"),
            ["project_id", "created_at"],
            unique=False,
        )

    op.create_table(
        "proposals",
        sa.Column("import_id", sa.String(length=32), nullable=True),
        sa.Column("session_id", sa.String(length=32), nullable=True),
        sa.Column("source_kind", sa.String(length=12), nullable=False),
        sa.Column("base_version", sa.Integer(), nullable=False),
        sa.Column(
            "extraction",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "changes",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "counts",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=18), nullable=False),
        sa.Column("applied_version_id", sa.String(length=32), nullable=True),
        sa.Column("decided_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "source_kind IN ('import', 'mcp', 'file_import')", name=op.f("ck_proposals_source_kind")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'applied', 'partially_applied', 'rejected', 'superseded', 'expired')",
            name=op.f("ck_proposals_status"),
        ),
        sa.CheckConstraint("base_version >= 1", name=op.f("ck_proposals_base_version")),
        sa.ForeignKeyConstraint(
            ["applied_version_id"],
            ["context_versions.id"],
            name=op.f("fk_proposals_applied_version_id_context_versions"),
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_user_id"],
            ["users.id"],
            name=op.f("fk_proposals_decided_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["import_id"],
            ["imports.id"],
            name=op.f("fk_proposals_import_id_imports"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_proposals_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_proposals_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposals")),
    )
    with op.batch_alter_table("proposals", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_proposals_project_id_status"), ["project_id", "status"], unique=False
        )

    op.create_table(
        "conflicts",
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("entity_type", sa.String(length=16), nullable=False),
        sa.Column("entity_id", sa.String(length=32), nullable=True),
        sa.Column("entity_key", sa.String(length=64), nullable=True),
        sa.Column(
            "existing_value",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "incoming_value",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("incoming_evidence", sa.String(length=280), nullable=True),
        sa.Column("fingerprint", sa.CHAR(length=64), nullable=False),
        sa.Column("proposal_id", sa.String(length=32), nullable=True),
        sa.Column("session_id", sa.String(length=32), nullable=True),
        sa.Column("detected_at_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=18), nullable=False),
        sa.Column("resolution_note", sa.String(length=500), nullable=True),
        sa.Column("resolved_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("resolved_in_version", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "(status = 'unresolved') = (resolved_at IS NULL)", name=op.f("ck_conflicts_resolved_at")
        ),
        sa.CheckConstraint(
            "kind IN ('decision_value', 'task_status', 'bug_status', 'goal', 'description', 'architecture', 'environment', 'tech_vs_decision', 'failure_repeat')",
            name=op.f("ck_conflicts_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('unresolved', 'kept_existing', 'accepted_incoming', 'custom', 'dismissed')",
            name=op.f("ck_conflicts_status"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_conflicts_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_conflicts_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proposal_id"],
            ["proposals.id"],
            name=op.f("fk_conflicts_proposal_id_proposals"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by_user_id"],
            ["users.id"],
            name=op.f("fk_conflicts_resolved_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conflicts")),
    )
    with op.batch_alter_table("conflicts", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_conflicts_project_id_status"), ["project_id", "status"], unique=False
        )
        batch_op.create_index(
            "uq_conflicts_open_fingerprint",
            ["project_id", "fingerprint"],
            unique=True,
            sqlite_where=sa.text("status = 'unresolved'"),
            postgresql_where=sa.text("status = 'unresolved'"),
        )

    op.create_table(
        "context_versions",
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("parent_number", sa.Integer(), nullable=True),
        sa.Column(
            "snapshot",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "change_summary",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("message", sa.String(length=500), nullable=True),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("session_id", sa.String(length=32), nullable=True),
        sa.Column("proposal_id", sa.String(length=32), nullable=True),
        sa.Column("actor_user_id", sa.String(length=32), nullable=True),
        sa.Column("actor_token_id", sa.String(length=32), nullable=True),
        sa.Column("context_quality", sa.SmallInteger(), nullable=False),
        sa.Column("token_estimate", sa.Integer(), nullable=False),
        sa.Column("token_method", sa.String(length=24), nullable=False),
        sa.Column("git_head_at_commit", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "source_kind IN ('manual', 'import', 'mcp', 'restore', 'file_import', 'conflict_resolution', 'system')",
            name=op.f("ck_context_versions_source_kind"),
        ),
        sa.CheckConstraint(
            "token_method IN ('heuristic_v1', 'tiktoken_cl100k', 'anthropic_count_tokens')",
            name=op.f("ck_context_versions_token_method"),
        ),
        sa.CheckConstraint(
            "(number = 1) = (parent_number IS NULL) AND (parent_number IS NULL OR parent_number < number)",
            name=op.f("ck_context_versions_parent_number"),
        ),
        sa.CheckConstraint(
            "context_quality BETWEEN 0 AND 100", name=op.f("ck_context_versions_context_quality")
        ),
        sa.CheckConstraint("number >= 1", name=op.f("ck_context_versions_number")),
        sa.CheckConstraint("token_estimate >= 0", name=op.f("ck_context_versions_token_estimate")),
        sa.ForeignKeyConstraint(
            ["actor_token_id"],
            ["api_tokens.id"],
            name=op.f("fk_context_versions_actor_token_id_api_tokens"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_context_versions_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"],
            ["agent_sessions.project_id", "agent_sessions.id"],
            name=op.f("fk_context_versions_project_id_agent_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_context_versions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proposal_id"],
            ["proposals.id"],
            name=op.f("fk_context_versions_proposal_id_proposals"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_context_versions")),
        sa.UniqueConstraint(
            "project_id", "number", name=op.f("uq_context_versions_project_id_number")
        ),
    )
    with op.batch_alter_table("context_versions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_context_versions_project_id_created_at"),
            ["project_id", "created_at"],
            unique=False,
        )

    op.create_table(
        "handoffs",
        sa.Column("version_id", sa.String(length=32), nullable=False),
        sa.Column("git_snapshot_id", sa.String(length=32), nullable=True),
        sa.Column("source_agent", sa.String(length=16), nullable=True),
        sa.Column("target", sa.String(length=10), nullable=False),
        sa.Column("budget_tokens", sa.Integer(), nullable=True),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column(
            "package",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("source_token_estimate", sa.Integer(), nullable=True),
        sa.Column("output_token_estimate", sa.Integer(), nullable=False),
        sa.Column("full_context_token_estimate", sa.Integer(), nullable=False),
        sa.Column("token_method", sa.String(length=24), nullable=False),
        sa.Column("quality_score", sa.SmallInteger(), nullable=False),
        sa.Column(
            "validation",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("warnings_overridden", sa.Boolean(), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=32), nullable=True),
        sa.Column("created_by_token_id", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "source_agent IN ('claude', 'chatgpt', 'codex', 'gemini', 'cursor', 'copilot', 'other', 'human')",
            name=op.f("ck_handoffs_source_agent"),
        ),
        sa.CheckConstraint(
            "target IN ('claude', 'chatgpt', 'gemini', 'cursor', 'generic')",
            name=op.f("ck_handoffs_target"),
        ),
        sa.CheckConstraint(
            "token_method IN ('heuristic_v1', 'tiktoken_cl100k', 'anthropic_count_tokens')",
            name=op.f("ck_handoffs_token_method"),
        ),
        sa.CheckConstraint(
            "quality_score BETWEEN 0 AND 100", name=op.f("ck_handoffs_quality_score")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_token_id"],
            ["api_tokens.id"],
            name=op.f("fk_handoffs_created_by_token_id_api_tokens"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_handoffs_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["git_snapshot_id"],
            ["git_snapshots.id"],
            name=op.f("fk_handoffs_git_snapshot_id_git_snapshots"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_handoffs_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["context_versions.id"],
            name=op.f("fk_handoffs_version_id_context_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_handoffs")),
    )
    with op.batch_alter_table("handoffs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_handoffs_project_id_created_at"),
            ["project_id", "created_at"],
            unique=False,
        )

    if op.get_context().dialect.supports_alter:
        for table, column, target, ondelete in _DEFERRED_FOREIGN_KEYS:
            op.create_foreign_key(
                op.f(f"fk_{table}_{column}_{target}"),
                table,
                target,
                [column],
                ["id"],
                ondelete=ondelete,
            )


def downgrade() -> None:
    if op.get_context().dialect.supports_alter:
        for table, column, target, _ in _DEFERRED_FOREIGN_KEYS:
            op.drop_constraint(op.f(f"fk_{table}_{column}_{target}"), table, type_="foreignkey")
    with op.batch_alter_table("handoffs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_handoffs_project_id_created_at"))

    op.drop_table("handoffs")
    with op.batch_alter_table("context_versions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_context_versions_project_id_created_at"))

    op.drop_table("context_versions")
    with op.batch_alter_table("conflicts", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_conflicts_open_fingerprint",
            sqlite_where=sa.text("status = 'unresolved'"),
            postgresql_where=sa.text("status = 'unresolved'"),
        )
        batch_op.drop_index(batch_op.f("ix_conflicts_project_id_status"))

    op.drop_table("conflicts")
    with op.batch_alter_table("proposals", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_proposals_project_id_status"))

    op.drop_table("proposals")
    with op.batch_alter_table("llm_interactions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_llm_interactions_project_id_created_at"))

    op.drop_table("llm_interactions")
    with op.batch_alter_table("failed_attempts", schema=None) as batch_op:
        batch_op.drop_index(
            "ix_failed_attempts_do_not_repeat",
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.drop_table("failed_attempts")
    with op.batch_alter_table("context_notes", schema=None) as batch_op:
        batch_op.drop_index(
            "ix_context_notes_open_by_kind",
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.drop_table("context_notes")
    with op.batch_alter_table("tech_stack_items", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_tech_stack_items_name",
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.drop_table("tech_stack_items")
    with op.batch_alter_table("tasks", schema=None) as batch_op:
        batch_op.drop_index(
            "ix_tasks_open_by_status",
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.drop_table("tasks")
    with op.batch_alter_table("project_files", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_project_files_path",
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.drop_table("project_files")
    with op.batch_alter_table("imports", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_imports_project_id_raw_sha256"))
        batch_op.drop_index(batch_op.f("ix_imports_project_id_created_at"))

    op.drop_table("imports")
    with op.batch_alter_table("decisions", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_decisions_one_active_key",
            sqlite_where=sa.text("status = 'active' AND archived_at IS NULL"),
            postgresql_where=sa.text("status = 'active' AND archived_at IS NULL"),
        )
        batch_op.drop_index(batch_op.f("ix_decisions_project_id_status"))

    op.drop_table("decisions")
    with op.batch_alter_table("bugs", schema=None) as batch_op:
        batch_op.drop_index(
            "ix_bugs_open_by_status",
            sqlite_where=sa.text("archived_at IS NULL"),
            postgresql_where=sa.text("archived_at IS NULL"),
        )

    op.drop_table("bugs")
    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_audit_logs_project_id_occurred_at"))
        batch_op.drop_index(batch_op.f("ix_audit_logs_actor_user_id_occurred_at"))
        batch_op.drop_index(batch_op.f("ix_audit_logs_action_occurred_at"))

    op.drop_table("audit_logs")
    with op.batch_alter_table("project_members", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_project_members_one_owner",
            sqlite_where=sa.text("role = 'owner'"),
            postgresql_where=sa.text("role = 'owner'"),
        )
        batch_op.drop_index(batch_op.f("ix_project_members_user_id"))

    op.drop_table("project_members")
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_jobs_status"))
        batch_op.drop_index(batch_op.f("ix_jobs_project_id_created_at"))

    op.drop_table("jobs")
    with op.batch_alter_table("git_snapshots", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_git_snapshots_project_id_taken_at"))

    op.drop_table("git_snapshots")
    op.drop_table("context_heads")
    with op.batch_alter_table("refresh_tokens", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_refresh_tokens_user_id"))
        batch_op.drop_index(batch_op.f("ix_refresh_tokens_family_id"))

    op.drop_table("refresh_tokens")
    with op.batch_alter_table("api_tokens", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_api_tokens_user_id"))
        batch_op.drop_index(batch_op.f("ix_api_tokens_scope_project_id"))

    op.drop_table("api_tokens")
    with op.batch_alter_table("agent_sessions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_agent_sessions_project_id_started_at"))

    op.drop_table("agent_sessions")
    op.drop_table("projects")
    op.drop_table("login_links")
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_users_one_local_owner",
            sqlite_where=sa.text("is_local_owner"),
            postgresql_where=sa.text("is_local_owner"),
        )

    op.drop_table("users")
