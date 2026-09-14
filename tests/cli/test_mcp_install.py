"""``cb mcp install`` (PLAN §16.3, §19 Phase 13): mints a scoped MCP token, writes the host config
and ``.contextbridge/project.toml``, and — the Security checklist's specific requirement — never
writes the token into the generated host config.
"""

import json
from pathlib import Path

import pytest

from contextbridge_cli.mcp_install import install
from contextbridge_core import credentials
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.project import ProjectCreateRequest


def owner_actor(bridge: LocalContextBridge) -> Actor:
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)


def test_install_writes_config_and_a_token_that_never_appears_in_it(
    bridge: LocalContextBridge, tmp_path: Path
) -> None:
    actor = owner_actor(bridge)
    bridge.create_project(actor, ProjectCreateRequest(name="SentinelPay", slug="sentinelpay"))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()

    result = install(
        bridge, actor, slug="sentinelpay", repo_dir=repo_dir, data_dir=bridge.settings.data_dir
    )

    mcp_json = json.loads(result.mcp_json_path.read_text())
    assert mcp_json == {
        "mcpServers": {
            "contextbridge": {"command": "contextbridge-mcp", "args": ["--project", "sentinelpay"]}
        }
    }
    raw_text = result.mcp_json_path.read_text()
    (token,) = [
        row for row in bridge.list_tokens(actor) if row.id == result.token_id
    ]  # sanity: the token really was created
    assert token.id == result.token_id
    stored = credentials.read_token(bridge.settings.data_dir, result.project_id)
    assert stored is not None
    assert stored not in raw_text  # the raw token never appears in the host config

    project_toml = result.project_toml_path.read_text()
    assert f'project_id = "{result.project_id}"' in project_toml
    assert 'slug = "sentinelpay"' in project_toml


def test_install_preserves_other_mcp_servers_already_in_the_file(
    bridge: LocalContextBridge, tmp_path: Path
) -> None:
    actor = owner_actor(bridge)
    bridge.create_project(actor, ProjectCreateRequest(name="SentinelPay", slug="sentinelpay"))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"other": {"command": "other-server"}}}), encoding="utf-8"
    )

    result = install(
        bridge, actor, slug="sentinelpay", repo_dir=repo_dir, data_dir=bridge.settings.data_dir
    )

    data = json.loads(result.mcp_json_path.read_text())
    assert set(data["mcpServers"]) == {"other", "contextbridge"}


def test_install_refuses_an_unverified_client(bridge: LocalContextBridge, tmp_path: Path) -> None:
    actor = owner_actor(bridge)
    bridge.create_project(actor, ProjectCreateRequest(name="SentinelPay", slug="sentinelpay"))
    with pytest.raises(ContextBridgeError) as error:
        install(
            bridge, actor, slug="sentinelpay", repo_dir=tmp_path,
            data_dir=bridge.settings.data_dir, client="cursor",
        )  # fmt: skip
    assert error.value.code is ErrorCode.VALIDATION_ERROR


def test_install_reports_an_unknown_project(bridge: LocalContextBridge, tmp_path: Path) -> None:
    actor = owner_actor(bridge)
    with pytest.raises(ContextBridgeError) as error:
        install(
            bridge, actor, slug="no-such-project", repo_dir=tmp_path,
            data_dir=bridge.settings.data_dir,
        )  # fmt: skip
    assert error.value.code is ErrorCode.NOT_FOUND
