"""Phase 4 acceptance (1): the Alembic baseline upgrades and downgrades on SQLite and Postgres, and
the migrated schema matches the models exactly (no drift between migration and code)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, make_url

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.infra.db.engine import Database, head_revision, resolve_url
from contextbridge_core.infra.db.models import Base
from contextbridge_core.local import LocalContextBridge, migrate_database
from contextbridge_core.settings import CoreSettings

ROOT = Path(__file__).resolve().parents[2]

# PLAN §6, including refresh_tokens (Phase 16, cloud password sign-in).
PLANNED_TABLES = {
    "users",
    "api_tokens",
    "refresh_tokens",
    "login_links",
    "projects",
    "project_members",
    "context_heads",
    "context_versions",
    "agent_sessions",
    "tasks",
    "decisions",
    "failed_attempts",
    "bugs",
    "context_notes",
    "tech_stack_items",
    "project_files",
    "imports",
    "proposals",
    "conflicts",
    "jobs",
    "llm_interactions",
    "git_snapshots",
    "handoffs",
    "audit_logs",
}


def table_names(database: Database) -> set[str]:
    return set(inspect(database.engine).get_table_names())


def test_models_cover_every_planned_table() -> None:
    assert set(Base.metadata.tables) == PLANNED_TABLES


def test_upgrade_head_and_downgrade_base(database_url: str, tmp_path: Path) -> None:
    database = Database(resolve_url(database_url, tmp_path))
    try:
        assert database.current_revision() is None
        database.upgrade()
        assert database.current_revision() == head_revision() == "0001"
        assert table_names(database) == PLANNED_TABLES | {"alembic_version"}

        database.downgrade("base")
        assert database.current_revision() is None
        assert table_names(database) <= {"alembic_version"}

        database.upgrade()  # and back again
        assert table_names(database) == PLANNED_TABLES | {"alembic_version"}
    finally:
        database.close()


def test_migrated_schema_matches_the_models(database: Database) -> None:
    with database.engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    assert differences == []


def test_alembic_command_line(database_url: str) -> None:
    """The literal acceptance commands, run the way a developer would run them."""
    env = {**os.environ, "CB_DATABASE_URL": database_url}
    outputs = []
    for args in (["upgrade", "head"], ["downgrade", "base"], ["upgrade", "head"]):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        outputs.append(result.stdout + result.stderr)
    assert "Running upgrade  -> 0001" in outputs[0]
    assert "Running downgrade 0001 -> " in outputs[1]
    password = make_url(database_url).password
    if password:
        assert all(str(password) not in output for output in outputs)


def test_local_mode_migrates_itself(bridge: LocalContextBridge) -> None:
    assert bridge.database.current_revision() == head_revision()


def test_cloud_mode_refuses_an_outdated_schema_until_migrated(
    tmp_path: Path, database_url: str
) -> None:
    settings = CoreSettings(  # type: ignore[call-arg]
        _env_file=None,
        mode="cloud",
        jwt_secret="s" * 32,
        data_dir=tmp_path,
        database_url=database_url,
    )
    with pytest.raises(ContextBridgeError) as error:
        LocalContextBridge(settings)
    assert error.value.code is ErrorCode.DATABASE_NOT_READY
    assert "manage migrate" in error.value.message

    assert "schema revision 0001" in migrate_database(settings)
    LocalContextBridge(settings).close()
