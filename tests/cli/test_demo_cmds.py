"""``cb demo`` (PLAN §19 Phase 18 acceptance (1) and (2))."""

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app


def test_demo_seeds_four_sessions_a_git_warning_and_a_handoff(
    runner: CliRunner, cli_env: Path
) -> None:
    result = runner.invoke(app, ["demo"])
    assert result.exit_code == 0, result.output
    assert "version 5" in result.output.lower()

    # The budgeted handoff created at the end should show a real, measured reduction (not an
    # unbudgeted 1:1 render) - PLAN §19 Phase 18 acceptance (1)'s "a real token reduction".
    match = re.search(r"(\d+) tokens \(full context: (\d+)\)", result.output)
    assert match is not None, result.output
    output_tokens, full_context_tokens = int(match.group(1)), int(match.group(2))
    assert 0 < output_tokens < full_context_tokens

    export = runner.invoke(app, ["export", "--project", "sentinelpay"])
    assert export.exit_code == 0, export.output
    package = json.loads(export.output)

    statuses = {task["title"]: task["status"] for task in package["content"]["tasks"]}
    assert statuses["Implement JWT authentication"] == "done"
    assert statuses["Implement WebSocket alerts"] == "active"

    failures = package["content"]["failed_attempts"]
    assert len(failures) == 1
    assert failures[0]["do_not_repeat"] is True
    assert "poll" in failures[0]["attempt"].lower()

    decisions = {d["key"]: d["status"] for d in package["content"]["decisions"]}
    assert decisions["realtime.transport"] == "active"

    findings = package["live"]["git"]["findings"]
    assert any(finding["code"] == "DONE_TASK_UNCOMMITTED" for finding in findings)

    status = runner.invoke(app, ["status", "--project", "sentinelpay"])
    assert status.exit_code == 0, status.output


def test_demo_refuses_to_reseed_an_existing_project(runner: CliRunner, cli_env: Path) -> None:
    first = runner.invoke(app, ["demo"])
    assert first.exit_code == 0, first.output

    second = runner.invoke(app, ["demo"])
    assert second.exit_code != 0
    assert "sentinelpay" in second.output.lower()
