"""``cb tasks|decisions|failures|bugs add|list|...`` (PLAN §16.3)."""

import json
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from contextbridge_cli.app import app


def _init(runner: CliRunner, cli_repo: Path) -> None:
    result = runner.invoke(app, ["init", str(cli_repo), "--name", "X", "--slug", "proj-x", "--yes"])
    assert result.exit_code == 0, result.output


def _section(runner: CliRunner, section: str) -> list[dict[str, Any]]:
    """Reads a section as JSON rather than parsing rendered ``list`` output - Rich wraps table
    cells at the test runner's narrow default width, truncating long ids with an ellipsis."""
    result = runner.invoke(app, ["context", "--section", section, "--json"])
    assert result.exit_code == 0, result.output
    items: list[dict[str, Any]] = json.loads(result.output)
    return items


def test_tasks_add_start_done_list(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)

    add = runner.invoke(app, ["tasks", "add", "Ship it", "--status", "pending"])
    assert add.exit_code == 0, add.output

    listing = runner.invoke(app, ["tasks", "list"])
    assert listing.exit_code == 0, listing.output
    assert "Ship it" in listing.output
    (task,) = _section(runner, "tasks")
    task_id = task["id"]

    started = runner.invoke(app, ["tasks", "start", task_id])
    assert started.exit_code == 0, started.output
    assert "active" in started.output

    done = runner.invoke(app, ["tasks", "done", task_id])
    assert done.exit_code == 0, done.output
    assert "done" in done.output

    filtered = runner.invoke(app, ["tasks", "list", "--status", "done"])
    assert filtered.exit_code == 0, filtered.output
    assert "Ship it" in filtered.output


def test_decisions_add_and_revert(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)

    add = runner.invoke(
        app,
        [
            "decisions",
            "add",
            "database.primary",
            "Use PostgreSQL",
            "--reason",
            "strong JSON support",
        ],
    )
    assert add.exit_code == 0, add.output

    listing = runner.invoke(app, ["decisions", "list"])
    assert listing.exit_code == 0, listing.output
    (decision,) = _section(runner, "decisions")

    reverted = runner.invoke(app, ["decisions", "revert", decision["id"]])
    assert reverted.exit_code == 0, reverted.output
    assert "reverted" in reverted.output


def test_failures_add_and_list(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)

    add = runner.invoke(
        app, ["failures", "add", "Tried polling every 5s", "--outcome", "abandoned"]
    )
    assert add.exit_code == 0, add.output

    listing = runner.invoke(app, ["failures", "list"])
    assert listing.exit_code == 0, listing.output
    assert "Tried polling every 5s" in listing.output


def test_bugs_add_done_wontfix(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)

    add = runner.invoke(app, ["bugs", "add", "Crash on save", "--severity", "high"])
    assert add.exit_code == 0, add.output
    (bug,) = _section(runner, "bugs")

    resolved = runner.invoke(app, ["bugs", "done", bug["id"]])
    assert resolved.exit_code == 0, resolved.output
    assert "resolved" in resolved.output

    add2 = runner.invoke(app, ["bugs", "add", "Cosmetic glitch", "--severity", "low"])
    assert add2.exit_code == 0, add2.output
    open_bugs = [row for row in _section(runner, "bugs") if row["status"] == "open"]
    (open_bug,) = open_bugs
    wontfix = runner.invoke(app, ["bugs", "wontfix", open_bug["id"]])
    assert wontfix.exit_code == 0, wontfix.output
    assert "wontfix" in wontfix.output
