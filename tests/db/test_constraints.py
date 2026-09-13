"""Phase 4 acceptance (2) and (3): the database itself enforces the rules the plan relies on, on
SQLite and Postgres alike, even if application code has a bug."""

import stat
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, StatementError

from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import (
    AgentSession,
    ApiToken,
    AuditLog,
    Base,
    Conflict,
    ContextHead,
    ContextVersion,
    Decision,
    FailedAttempt,
    Handoff,
    Project,
    ProjectMember,
    Task,
    User,
)
from contextbridge_core.infra.db.repositories import ProjectRepository
from tests.db import factories as f
from tests.db.factories import NOW, insert, seed_project


def rejected(database: Database, *rows: Any) -> None:
    with pytest.raises(IntegrityError):
        insert(database, *rows)


# ------------------------------------------------------------------ acceptance (2)


def test_a_second_active_decision_with_the_same_key_fails(database: Database) -> None:
    """Invariant I2: at most one active decision per key. The conflict model relies on it."""
    _, project_id = seed_project(database)
    insert(database, f.decision(project_id))
    rejected(database, f.decision(project_id, decision="Use MongoDB", value_norm="mongodb"))

    # Superseded and archived decisions do not count; other keys and projects are independent.
    insert(
        database,
        f.decision(project_id, status="superseded"),
        f.decision(project_id, archived_at=NOW, archived_in_version=1),
        f.decision(project_id, key="auth.method", decision="Use JWT", value_norm="jwt"),
    )
    _, other_project = seed_project(database)
    insert(database, f.decision(other_project))


def test_a_second_project_owner_fails(database: Database) -> None:
    _, project_id = seed_project(database)
    second = f.user()
    insert(database, second)
    rejected(database, f.member(project_id, second.id, "owner"))
    insert(database, f.member(project_id, second.id, "editor"))


def test_mcp_tokens_must_be_scoped_and_can_never_write(database: Database) -> None:
    owner_id, project_id = seed_project(database)
    rejected(database, f.token(owner_id, client_kind="mcp", scope_project_id=None))
    rejected(
        database,
        f.token(owner_id, client_kind="mcp", scope_project_id=project_id, permission="write"),
    )
    insert(
        database,
        f.token(owner_id, client_kind="mcp", scope_project_id=project_id, permission="propose"),
        f.token(owner_id, client_kind="cli", scope_project_id=None, permission="admin"),
    )


def test_task_status_and_its_timestamps_must_agree(database: Database) -> None:
    _, project_id = seed_project(database)
    rejected(database, f.task(project_id, status="done"))  # done without completed_at
    rejected(database, f.task(project_id, status="pending", completed_at=NOW))
    rejected(database, f.task(project_id, status="blocked"))  # blocked without a reason
    insert(
        database,
        f.task(project_id, status="done", completed_at=NOW),
        f.task(project_id, status="blocked", blocked_reason="Waiting for the payment API keys"),
    )


# ------------------------------------------------------------------ acceptance (3)


def test_rows_cannot_point_into_another_project(database: Database) -> None:
    """Composite foreign keys (§6.1, invariant I5)."""
    _, project_a = seed_project(database)
    _, project_b = seed_project(database)
    task_a = f.task(project_a)
    session_a = f.session(project_a)
    old_decision_a = f.decision(project_a, status="superseded")
    insert(database, task_a, session_a, old_decision_a)

    rejected(database, f.failed_attempt(project_b, related_task_id=task_a.id))
    rejected(database, f.task(project_b, source_session_id=session_a.id))
    rejected(database, f.decision(project_b, supersedes_id=old_decision_a.id))
    rejected(database, f.failed_attempt(project_a, related_task_id="task_" + "0" * 26))

    # The same references inside one project are fine.
    insert(
        database,
        f.failed_attempt(project_a, related_task_id=task_a.id),
        f.task(project_a, source_session_id=session_a.id),
        f.decision(project_a, supersedes_id=old_decision_a.id),
    )


# ------------------------------------------------------------------ other integrity rules

FACTORIES = {"task": f.task, "decision": f.decision, "session": f.session, "conflict": f.conflict}


@pytest.mark.parametrize(
    ("kind", "field", "value"),
    [
        ("task", "priority", "urgent"),
        ("task", "status", "started"),
        ("task", "source_kind", "email"),
        ("decision", "status", "maybe"),
        ("session", "agent", "skynet"),
        ("conflict", "status", "ignored"),
    ],
)
def test_unknown_enum_values_are_rejected(
    database: Database, kind: str, field: str, value: str
) -> None:
    _, project_id = seed_project(database)
    rejected(database, FACTORIES[kind](project_id, **{field: value}))


def test_there_is_only_one_local_owner(database: Database) -> None:
    insert(database, f.user(is_local_owner=True))
    rejected(database, f.user(is_local_owner=True))
    insert(database, f.user(), f.user())


def test_emails_are_stored_lowercase(database: Database) -> None:
    rejected(database, f.user(email="Dev@Example.com"))


def test_one_open_conflict_per_fingerprint(database: Database) -> None:
    """Re-importing the same chat must not create duplicate open conflicts."""
    _, project_id = seed_project(database)
    insert(database, f.conflict(project_id))
    rejected(database, f.conflict(project_id))
    insert(database, f.conflict(project_id, status="dismissed", resolved_at=NOW))


def test_deleting_a_project_removes_its_rows_but_keeps_the_audit_trail(
    database: Database,
) -> None:
    owner_id, project_id = seed_project(database)
    session = f.session(project_id)
    task = f.task(project_id, source_session_id=session.id)
    version = f.version(project_id)
    insert(
        database,
        session,
        task,
        f.failed_attempt(project_id, related_task_id=task.id),
        f.decision(project_id),
        version,
        f.head(project_id, version),
        f.handoff(project_id, version.id),
        f.conflict(project_id),
        f.token(owner_id, client_kind="mcp", scope_project_id=project_id),
        f.audit(project_id),
    )

    with database.transaction() as db_session:
        assert ProjectRepository(db_session).delete(project_id)

    owned = (
        Project,
        ProjectMember,
        AgentSession,
        Task,
        FailedAttempt,
        Decision,
        ContextVersion,
        ContextHead,
        Handoff,
        Conflict,
        ApiToken,
    )
    with database.transaction() as db_session:
        for model in owned:
            count = db_session.scalar(select(func.count()).select_from(model))
            assert count == 0, model.__tablename__
        audit = db_session.scalars(select(AuditLog)).all()
        assert len(audit) == 1 and audit[0].project_id is None
        assert db_session.get(User, owner_id) is not None


def test_timestamps_come_back_in_utc_and_naive_values_are_refused(database: Database) -> None:
    india = timezone(timedelta(hours=5, minutes=30))
    local_time = datetime(2026, 9, 13, 17, 30, tzinfo=india)
    row = f.user(created_at=local_time, updated_at=local_time)
    insert(database, row)
    with database.transaction() as db_session:
        stored = db_session.get(User, row.id)
        assert stored is not None
        assert stored.created_at == local_time  # the same instant...
        assert stored.created_at.tzinfo is UTC  # ...expressed in UTC

    with pytest.raises(StatementError, match="naive"):
        insert(database, f.user(created_at=datetime(2026, 9, 13, 12, 0)))


def test_sqlite_connection_settings(database: Database) -> None:
    if database.backend != "sqlite":
        pytest.skip("SQLite-specific settings")
    with database.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000
    assert database.url.database is not None
    assert stat.S_IMODE(Path(database.url.database).stat().st_mode) == 0o600


def test_every_enum_value_fits_its_column() -> None:
    """Guards against VARCHAR widths that are too small for an allowed value (ADR-015)."""
    checked = 0
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if "values" not in constraint.info:
                continue
            column = constraint.info["column"]
            length = table.c[column].type.length
            too_long = [value for value in constraint.info["values"] if len(value) > length]
            assert not too_long, f"{table.name}.{column} VARCHAR({length}) is too short: {too_long}"
            checked += 1
    assert checked >= 40
