"""``cb resume``, ``cb export``, ``cb import``, ``cb mcp install`` (PLAN §12, §15, §16.3, §7.7)."""

import json
from pathlib import Path

from typer.testing import CliRunner

from contextbridge_cli.app import app


def _init(runner: CliRunner, cli_repo: Path, slug: str = "proj-x") -> None:
    result = runner.invoke(app, ["init", str(cli_repo), "--name", slug, "--slug", slug, "--yes"])
    assert result.exit_code == 0, result.output


def test_resume_prints_a_prompt_without_recording_a_handoff(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    result = runner.invoke(app, ["resume", "--target", "generic"])
    assert result.exit_code == 0, result.output
    assert "PROJECT DATA" in result.output


def test_export_then_import_into_the_same_project_is_all_skip(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    """Re-importing a project's own export into itself changes nothing - every item already
    matches exactly, so the merge classifier should SKIP all of it, not silently duplicate it."""
    _init(runner, cli_repo)
    add_result = runner.invoke(app, ["tasks", "add", "Design the schema", "--project", "proj-x"])
    assert add_result.exit_code == 0, add_result.output

    out_path = cli_repo / "export.json"
    export_result = runner.invoke(app, ["export", "--out", str(out_path), "--project", "proj-x"])
    assert export_result.exit_code == 0, export_result.output
    package = json.loads(out_path.read_text())
    assert package["format"] == "contextbridge.package"
    assert package["content"]["tasks"][0]["title"] == "Design the schema"

    import_result = runner.invoke(app, ["import", str(out_path), "--yes", "--project", "proj-x"])
    assert import_result.exit_code == 0, import_result.output
    assert "valid package" in import_result.output
    assert "SKIP=1" in import_result.output
    assert "AUTO=0" in import_result.output
    # SKIP-class changes are never selected for apply; nothing new to commit.
    assert "Nothing selected to apply" in import_result.output


def test_import_package_restores_content_into_a_fresh_project(
    runner: CliRunner, cli_env: Path, cli_repo: Path, tmp_path: Path
) -> None:
    """The actual migration scenario: export from one project, import into a different, empty
    one (standing in for e.g. a fresh cloud deployment) - everything should land as AUTO and
    --yes should apply all of it in one shot."""
    source_repo = tmp_path / "source"
    source_repo.mkdir()
    _init(runner, source_repo, slug="source-proj")
    add_result = runner.invoke(app, ["tasks", "add", "Set up CI", "--project", "source-proj"])
    assert add_result.exit_code == 0, add_result.output
    out_path = tmp_path / "export.json"
    export_result = runner.invoke(
        app, ["export", "--out", str(out_path), "--project", "source-proj"]
    )
    assert export_result.exit_code == 0, export_result.output

    _init(runner, cli_repo, slug="dest-proj")
    import_result = runner.invoke(app, ["import", str(out_path), "--yes", "--project", "dest-proj"])
    assert import_result.exit_code == 0, import_result.output
    assert "AUTO=1" in import_result.output
    assert "Applied. New version: 2." in import_result.output

    list_result = runner.invoke(app, ["tasks", "list", "--project", "dest-proj"])
    assert list_result.exit_code == 0, list_result.output
    assert "Set up CI" in list_result.output


def test_import_validate_only_does_not_propose_anything(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    out_path = cli_repo / "export.json"
    runner.invoke(app, ["export", "--out", str(out_path), "--project", "proj-x"])

    result = runner.invoke(app, ["import", str(out_path), "--validate-only", "--project", "proj-x"])
    assert result.exit_code == 0, result.output
    assert "valid package" in result.output
    assert "AUTO=" not in result.output


def test_import_reports_a_missing_file(runner: CliRunner, cli_env: Path, cli_repo: Path) -> None:
    result = runner.invoke(app, ["import", str(cli_repo / "nope.json")])
    assert result.exit_code == 1, result.output


def test_import_rejects_a_corrupted_package(
    runner: CliRunner, cli_env: Path, cli_repo: Path
) -> None:
    _init(runner, cli_repo)
    out_path = cli_repo / "export.json"
    runner.invoke(app, ["export", "--out", str(out_path), "--project", "proj-x"])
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
