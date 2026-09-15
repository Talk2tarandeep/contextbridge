"""``cb token list|create|revoke`` and ``cb git status|sync`` (PLAN §15.4, §11, §16.3)."""

import re
from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app


def _init(runner: CliRunner, cli_repo: Path) -> None:
    result = runner.invoke(app, ["init", str(cli_repo), "--name", "X", "--slug", "proj-x", "--yes"])
    assert result.exit_code == 0, result.output


def test_token_create_list_revoke(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)

    created = runner.invoke(app, ["token", "create", "my token", "--permission", "read"])
    assert created.exit_code == 0, created.output
    assert "shown once" in created.output
    match = re.search(r"tok_[0-9A-HJKMNP-TV-Z]{26}", created.output)
    assert match is not None, created.output
    token_id = match.group(0)

    listing = runner.invoke(app, ["token", "list"])
    assert listing.exit_code == 0, listing.output

    revoked = runner.invoke(app, ["token", "revoke", token_id])
    assert revoked.exit_code == 0, revoked.output


def test_git_status_without_a_linked_repo(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    # cli_repo is not a Git repository at all, and cb init still links repo_path to it.
    _init(runner, cli_repo)
    result = runner.invoke(app, ["git", "status"])
    assert result.exit_code == 0, result.output
