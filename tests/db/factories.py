"""Valid database rows for tests. Each helper fills every required column; tests override fields."""

import hashlib
from datetime import UTC, datetime
from typing import Any

from contextbridge_core.ids import new_id
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import (
    AgentSession,
    ApiToken,
    AuditLog,
    Conflict,
    ContextHead,
    ContextVersion,
    Decision,
    FailedAttempt,
    Handoff,
    Import,
    Job,
    Project,
    ProjectMember,
    Proposal,
    Task,
    User,
)

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def user(**overrides: Any) -> User:
    user_id = new_id("usr")
    values: dict[str, Any] = {
        "id": user_id,
        "email": f"{user_id.lower()}@example.com",
        "password_hash": None,
        "display_name": "Dev",
        "is_local_owner": False,
        "is_active": True,
        "failed_login_count": 0,
        "locked_until": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return User(**(values | overrides))


def project(owner_id: str, **overrides: Any) -> Project:
    project_id = new_id("prj")
    values: dict[str, Any] = {
        "id": project_id,
        "owner_id": owner_id,
        "slug": f"p-{project_id[-12:].lower()}",
        "name": "SentinelPay",
        "repo_path": None,
        "repo_remote_url": None,
        "status": "active",
        "settings": {},
        "published_handoff_id": None,
        "last_activity_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return Project(**(values | overrides))


def member(project_id: str, user_id: str, role: str = "owner") -> ProjectMember:
    return ProjectMember(project_id=project_id, user_id=user_id, role=role, added_at=NOW)


def token(user_id: str, **overrides: Any) -> ApiToken:
    token_id = new_id("tok")
    values: dict[str, Any] = {
        "id": token_id,
        "user_id": user_id,
        "name": "test token",
        "prefix": "cbt_test",
        "token_hash": digest(token_id),
        "client_kind": "cli",
        "scope_project_id": None,
        "permission": "read",
        "expires_at": None,
        "last_used_at": None,
        "revoked_at": None,
        "created_at": NOW,
    }
    return ApiToken(**(values | overrides))


def session(project_id: str, **overrides: Any) -> AgentSession:
    values: dict[str, Any] = {
        "id": new_id("ses"),
        "project_id": project_id,
        "agent": "claude",
        "agent_detail": None,
        "label": "Backend implementation",
        "origin": "manual",
        "started_at": NOW,
        "ended_at": None,
        "summary": None,
        "created_by_user_id": None,
        "created_at": NOW,
    }
    return AgentSession(**(values | overrides))


def _item(prefix: str, project_id: str) -> dict[str, Any]:
    return {
        "id": new_id(prefix),
        "project_id": project_id,
        "priority": "medium",
        "priority_locked": False,
        "created_in_version": 1,
        "updated_in_version": 1,
        "source_kind": "manual",
        "source_session_id": None,
        "source_agent": None,
        "evidence": None,
        "created_at": NOW,
        "updated_at": NOW,
        "archived_at": None,
        "archived_in_version": None,
    }


def task(project_id: str, **overrides: Any) -> Task:
    values = _item("task", project_id) | {
        "title": "Implement JWT authentication",
        "title_norm": "implement jwt authentication",
        "description": None,
        "status": "pending",
        "blocked_reason": None,
        "status_changed_at": NOW,
        "completed_at": None,
        "related_files": [],
        "sort_order": 0,
    }
    return Task(**(values | overrides))


def decision(project_id: str, **overrides: Any) -> Decision:
    values = _item("dec", project_id) | {
        "key": "database.primary",
        "decision": "Use PostgreSQL",
        "value_norm": "postgresql",
        "reason": None,
        "alternatives": [],
        "status": "active",
        "supersedes_id": None,
        "decided_at": NOW,
    }
    return Decision(**(values | overrides))


def failed_attempt(project_id: str, **overrides: Any) -> FailedAttempt:
    values = _item("fail", project_id) | {
        "attempt": "Poll the server for updates",
        "attempt_norm": "poll the server for updates",
        "outcome": "rejected",
        "reason": None,
        "recommendation": None,
        "do_not_repeat": True,
        "related_task_id": None,
        "related_decision_key": None,
        "attempted_at": None,
    }
    return FailedAttempt(**(values | overrides))


def version(project_id: str, number: int = 1, **overrides: Any) -> ContextVersion:
    values: dict[str, Any] = {
        "id": new_id("ver"),
        "project_id": project_id,
        "number": number,
        "parent_number": None if number == 1 else number - 1,
        "snapshot": {},
        "content_hash": digest(f"{project_id}:{number}"),
        "change_summary": {},
        "message": None,
        "source_kind": "manual",
        "session_id": None,
        "proposal_id": None,
        "actor_user_id": None,
        "actor_token_id": None,
        "context_quality": 50,
        "token_estimate": 0,
        "token_method": "heuristic_v1",
        "git_head_at_commit": None,
        "created_at": NOW,
    }
    return ContextVersion(**(values | overrides))


def head(project_id: str, version_row: ContextVersion) -> ContextHead:
    return ContextHead(
        project_id=project_id,
        head_number=version_row.number,
        head_version_id=version_row.id,
        description="",
        goal="",
        architecture={},
        environment={},
        field_provenance={},
        content_hash=version_row.content_hash,
        updated_at=NOW,
    )


def handoff(project_id: str, version_id: str, **overrides: Any) -> Handoff:
    values: dict[str, Any] = {
        "id": new_id("hof"),
        "project_id": project_id,
        "version_id": version_id,
        "git_snapshot_id": None,
        "source_agent": "claude",
        "target": "chatgpt",
        "budget_tokens": None,
        "content_markdown": "# Handoff",
        "package": {},
        "source_token_estimate": None,
        "output_token_estimate": 10,
        "full_context_token_estimate": 10,
        "token_method": "heuristic_v1",
        "quality_score": 50,
        "validation": [],
        "warnings_overridden": False,
        "created_by_user_id": None,
        "created_by_token_id": None,
        "created_at": NOW,
    }
    return Handoff(**(values | overrides))


def job(project_id: str, **overrides: Any) -> Job:
    values: dict[str, Any] = {
        "id": new_id("job"),
        "project_id": project_id,
        "kind": "import_extraction",
        "status": "running",
        "progress": 10,
        "stage": "extracting",
        "message": None,
        "result_ref": None,
        "error_code": None,
        "error_message": None,
        "created_by_user_id": None,
        "created_at": NOW,
        "started_at": NOW,
        "finished_at": None,
        "heartbeat_at": None,
    }
    return Job(**(values | overrides))


def import_(project_id: str, **overrides: Any) -> Import:
    values: dict[str, Any] = {
        "id": new_id("imp"),
        "project_id": project_id,
        "session_id": None,
        "source_kind": "paste",
        "filename": None,
        "raw_sha256": digest("conversation text"),
        "raw_bytes": 100,
        "raw_token_estimate": 25,
        "clean_token_estimate": 0,
        "token_method": "heuristic_v1",
        "redaction_counts": {},
        "injection_findings": [],
        "chunk_count": 0,
        "provider": "heuristic",
        "model": None,
        "conversation_ended_at": None,
        "status": "queued",
        "error_code": None,
        "error_message": None,
        "raw_retained": False,
        "raw_text": None,
        "created_by_user_id": None,
        "created_at": NOW,
        "completed_at": None,
    }
    return Import(**(values | overrides))


def proposal(project_id: str, **overrides: Any) -> Proposal:
    values: dict[str, Any] = {
        "id": new_id("prp"),
        "project_id": project_id,
        "import_id": None,
        "session_id": None,
        "source_kind": "import",
        "base_version": 1,
        "extraction": {"schema_version": "1.0"},
        "changes": [],
        "counts": {"auto": 0, "review": 0, "conflict": 0, "skipped": 0, "quarantined": 0},
        "status": "pending",
        "applied_version_id": None,
        "decided_by_user_id": None,
        "created_at": NOW,
        "decided_at": None,
        "expires_at": NOW,
    }
    return Proposal(**(values | overrides))


def conflict(project_id: str, **overrides: Any) -> Conflict:
    values: dict[str, Any] = {
        "id": new_id("cfl"),
        "project_id": project_id,
        "kind": "decision_value",
        "entity_type": "decision",
        "entity_id": None,
        "entity_key": "database.primary",
        "existing_value": {"value": "postgresql"},
        "incoming_value": {"value": "mongodb"},
        "incoming_evidence": None,
        "fingerprint": digest("decision_value|database.primary|mongodb"),
        "proposal_id": None,
        "session_id": None,
        "detected_at_version": 1,
        "status": "unresolved",
        "resolution_note": None,
        "resolved_by_user_id": None,
        "resolved_in_version": None,
        "created_at": NOW,
        "resolved_at": None,
    }
    return Conflict(**(values | overrides))


def audit(project_id: str | None, **overrides: Any) -> AuditLog:
    values: dict[str, Any] = {
        "id": new_id("aud"),
        "occurred_at": NOW,
        "actor_kind": "system",
        "actor_user_id": None,
        "actor_token_id": None,
        "project_id": project_id,
        "action": "context.commit",
        "entity_type": None,
        "entity_id": None,
        "request_id": None,
        "ip": None,
        "user_agent": None,
        "metadata_": {},
    }
    return AuditLog(**(values | overrides))


def insert(database: Database, *rows: Any) -> None:
    """Insert rows in one transaction, in the order given."""
    with database.transaction() as db_session:
        for row in rows:
            db_session.add(row)
            db_session.flush()


def seed_project(database: Database) -> tuple[str, str]:
    """A user who owns a new project. Returns (user_id, project_id)."""
    owner = user()
    new_project = project(owner.id)
    insert(database, owner, new_project, member(new_project.id, owner.id, "owner"))
    return owner.id, new_project.id
