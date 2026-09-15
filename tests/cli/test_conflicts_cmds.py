"""``cb conflicts list|resolve`` (PLAN §9.9, §16.3)."""

from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app


def _init(runner: CliRunner, cli_repo: Path) -> None:
    result = runner.invoke(app, ["init", str(cli_repo), "--name", "X", "--slug", "proj-x", "--yes"])
    assert result.exit_code == 0, result.output


def test_conflicts_list_is_empty_on_a_fresh_project(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    result = runner.invoke(app, ["conflicts", "list"])
    assert result.exit_code == 0, result.output
    assert "No conflicts" in result.output


def test_conflicts_resolve_rejects_more_than_one_choice(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    result = runner.invoke(app, ["conflicts", "resolve", "cfl_doesnotexist", "--keep", "--accept"])
    assert result.exit_code == 1, result.output
    assert "exactly one" in result.output


def test_conflicts_resolve_rejects_invalid_custom_json(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    result = runner.invoke(
        app, ["conflicts", "resolve", "cfl_doesnotexist", "--custom", "{not json"]
    )
    assert result.exit_code == 1, result.output
    assert "not valid JSON" in result.output


def test_conflicts_resolve_reports_not_found(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    fake_id = "cfl_" + "0" * 26
    result = runner.invoke(app, ["conflicts", "resolve", fake_id, "--keep"])
    assert result.exit_code == 1, result.output
