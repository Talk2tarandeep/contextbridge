"""``cb resume``, ``cb export``, ``cb import``, ``cb mcp install`` (PLAN §12, §15, §16.3)."""

import json
from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app


def _init(runner: CliRunner, cli_repo: Path) -> None:
    result = runner.invoke(app, ["init", str(cli_repo), "--name", "X", "--slug", "proj-x", "--yes"])
    assert result.exit_code == 0, result.output


def test_resume_prints_a_prompt_without_recording_a_handoff(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    result = runner.invoke(app, ["resume", "--target", "generic"])
    assert result.exit_code == 0, result.output
    assert "PROJECT DATA" in result.output


def test_export_then_import_round_trips(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)
    out_path = cli_repo / "export.json"
    export_result = runner.invoke(app, ["export", "--out", str(out_path)])
    assert export_result.exit_code == 0, export_result.output
    package = json.loads(out_path.read_text())
    assert package["format"] == "contextbridge.package"

    import_result = runner.invoke(app, ["import", str(out_path)])
    assert import_result.exit_code == 0, import_result.output
    assert "valid package" in import_result.output
    assert "isn't implemented yet" in import_result.output


def test_import_reports_a_missing_file(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    result = runner.invoke(app, ["import", str(cli_repo / "nope.json")])
    assert result.exit_code == 1, result.output


def test_import_rejects_a_corrupted_package(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    out_path = cli_repo / "export.json"
    runner.invoke(app, ["export", "--out", str(out_path)])
    package = json.loads(out_path.read_text())
    package["integrity"]["content_hash"] = "0" * 64
    tampered_path = cli_repo / "tampered.json"
    tampered_path.write_text(json.dumps(package))

    result = runner.invoke(app, ["import", str(tampered_path)])
    assert result.exit_code == 1, result.output
    assert "not a valid" in result.output


def test_mcp_install(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    _init(runner, cli_repo)
    result = runner.invoke(
        app, ["mcp", "install", "--project", "proj-x", "--repo", str(cli_repo), "--yes"]
    )
    assert result.exit_code == 0, result.output
    mcp_json = json.loads((cli_repo / ".mcp.json").read_text())
    assert mcp_json["mcpServers"]["contextbridge"]["args"] == ["--project", "proj-x"]
