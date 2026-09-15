"""PLAN §19 Phase 14 acceptance (1): a scripted end-to-end run in a temporary directory -
``cb init`` -> ``cb save fixture.md --yes`` -> ``cb status`` -> ``cb diff`` ->
``cb handoff --target claude --out h.md`` -> ``cb git`` - with the expected outputs and exit codes.
"""

from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app

FIXTURE = (
    Path(__file__).parent.parent / "fixtures" / "conversations" / "sentinelpay_session1.md"
).read_text(encoding="utf-8")


def test_end_to_end_flow(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    init_result = runner.invoke(
        app, ["init", str(cli_repo), "--name", "SentinelPay", "--slug", "sentinelpay", "--yes"]
    )
    assert init_result.exit_code == 0, init_result.output
    assert (cli_repo / ".contextbridge" / "project.toml").is_file()

    fixture_path = cli_repo / "session1.md"
    fixture_path.write_text(FIXTURE, encoding="utf-8")
    save_result = runner.invoke(
        app, ["save", str(fixture_path), "--yes", "--provider", "heuristic"]
    )
    assert save_result.exit_code == 0, save_result.output
    assert "AUTO=" in save_result.output

    status_result = runner.invoke(app, ["status"])
    assert status_result.exit_code == 0, status_result.output
    assert "SentinelPay" in status_result.output

    diff_result = runner.invoke(app, ["diff"])
    assert diff_result.exit_code == 0, diff_result.output

    handoff_path = cli_repo / "h.md"
    handoff_result = runner.invoke(
        app, ["handoff", "--target", "claude", "--out", str(handoff_path), "--force"]
    )
    assert handoff_result.exit_code == 0, handoff_result.output
    assert handoff_path.is_file()
    assert "<contextbridge_data" in handoff_path.read_text(encoding="utf-8")

    git_result = runner.invoke(app, ["git", "status"])
    assert git_result.exit_code == 0, git_result.output
    assert "No repository linked" in git_result.output


def test_status_without_init_fails_with_a_clear_exit_code(runner: CliRunner, cli_env: Path) -> None:
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "No ContextBridge project bound" in result.output
