"""PLAN §19 Phase 14 acceptance (4): ``cb doctor`` detects a deliberately corrupted head."""

import tomllib
from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app
from contextbridge_core.infra.db.engine import Database, resolve_url
from contextbridge_core.infra.db.repositories import ContextVersionRepository


def test_doctor_passes_on_a_healthy_project(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    init_result = runner.invoke(
        app, ["init", str(cli_repo), "--name", "X", "--slug", "proj-x", "--yes"]
    )
    assert init_result.exit_code == 0, init_result.output

    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "FAIL" not in result.output


def test_doctor_detects_a_corrupted_head(
    runner: CliRunner, cli_env: Path, cli_repo: Path, tmp_path: Path, database_url: str
) -> None:
    init_result = runner.invoke(
        app, ["init", str(cli_repo), "--name", "X", "--slug", "proj-x", "--yes"]
    )
    assert init_result.exit_code == 0, init_result.output

    project_toml = tomllib.loads((cli_repo / ".contextbridge" / "project.toml").read_text())
    project_id = project_toml["project_id"]

    database = Database(resolve_url(database_url, tmp_path))
    try:
        with database.transaction() as session:
            version = ContextVersionRepository(session).get(project_id, 1)
            assert version is not None
            version.content_hash = "0" * 64
    finally:
        database.close()

    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 10, result.output
    assert "FAIL" in result.output
    assert "head content integrity" in result.output
