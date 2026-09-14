"""``cb mcp install`` (PLAN §16.3): mint a project-scoped MCP token and write the host config.

The full ``cb`` Typer application arrives in Phase 14; this module is the command's real body,
exercised directly (by tests, and by the Phase 13 manual Claude Code trial) ahead of that CLI shell,
per PLAN §19 Phase 13's own Build note. It is otherwise a normal, thin adapter: one port call to
create the token, then file I/O — no business logic of its own.

The token is written only to ``~/.contextbridge/credentials.toml`` (mode 0600), never into the
host's project config file (PLAN §15.4: "Never in the host's MCP config file, because files like a
project ``.mcp.json`` may be committed to Git"). The host config's ``command``/``args`` are all
Claude Code ever needs to find and start the server; the server resolves its own token at
startup from ``credentials.toml``, keyed by the project id (``binding.py``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from contextbridge_core import credentials
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.schema.auth import Actor, TokenPermission
from contextbridge_core.schema.tokens import TokenCreateRequest

MCP_CONFIG_FILENAME = ".mcp.json"
PROJECT_TOML_DIR = ".contextbridge"
PROJECT_TOML_FILENAME = "project.toml"
VERIFIED_CLIENTS = ("claude-code",)


@dataclass(frozen=True)
class InstallResult:
    project_id: str
    token_id: str
    mcp_json_path: Path
    project_toml_path: Path


def install(
    port: ContextBridgePort,
    actor: Actor,
    *,
    slug: str,
    repo_dir: Path,
    data_dir: Path,
    client: str = "claude-code",
    permission: TokenPermission = "propose",
) -> InstallResult:
    """Writes ``<repo_dir>/.mcp.json`` and ``<repo_dir>/.contextbridge/project.toml``, and the
    token into ``<data_dir>/credentials.toml``. Callers (the CLI entry point below, or a test) are
    responsible for asking the user before calling this — it always writes."""
    if client not in VERIFIED_CLIENTS:
        verified = ", ".join(VERIFIED_CLIENTS)
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            f"'{client}' is not a verified client. Verified clients: {verified}. "
            "For any other client, configure it by hand: command 'contextbridge-mcp', "
            f"args ['--project', '{slug}'].",
        )
    project_id = port.resolve_project_by_slug(slug)
    if project_id is None:
        raise ContextBridgeError(ErrorCode.NOT_FOUND, f"No project with slug '{slug}' was found.")

    created = port.create_token(
        actor,
        TokenCreateRequest(
            name=f"MCP: {client}", client_kind="mcp", scope_project_id=project_id,
            permission=permission,
        ),
    )  # fmt: skip
    credentials.write_token(data_dir, project_id, created.token)

    mcp_json_path = _write_mcp_json(repo_dir, slug)
    project_toml_path = _write_project_toml(repo_dir, project_id=project_id, slug=slug)
    return InstallResult(
        project_id=project_id,
        token_id=created.summary.id,
        mcp_json_path=mcp_json_path,
        project_toml_path=project_toml_path,
    )


def _write_mcp_json(repo_dir: Path, slug: str) -> Path:
    path = repo_dir / MCP_CONFIG_FILENAME
    data: dict[str, object] = {"mcpServers": {}}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {"mcpServers": {}}
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        servers = {}
        data["mcpServers"] = servers
    servers["contextbridge"] = {"command": "contextbridge-mcp", "args": ["--project", slug]}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def _write_project_toml(repo_dir: Path, *, project_id: str, slug: str) -> Path:
    directory = repo_dir / PROJECT_TOML_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / PROJECT_TOML_FILENAME
    path.write_text(f'project_id = "{project_id}"\nslug = "{slug}"\n', encoding="utf-8")
    return path


def main() -> None:
    """A standalone entry point for the Phase 13 manual trial and ad-hoc use, ahead of the full
    ``cb`` Typer app (Phase 14): ``python -m contextbridge_cli.mcp_install --project <slug>``."""
    import argparse

    from contextbridge_core.local import LocalContextBridge
    from contextbridge_core.settings import CoreSettings

    parser = argparse.ArgumentParser(prog="cb mcp install")
    parser.add_argument("--project", required=True, help="Project slug")
    parser.add_argument("--client", default="claude-code", choices=VERIFIED_CLIENTS)
    parser.add_argument("--repo", default=".", help="Repository directory to write config into")
    parser.add_argument(
        "--permission", default="propose", choices=("read", "propose"), help="Token permission"
    )
    parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation")
    args = parser.parse_args()

    repo_dir = Path(args.repo).resolve()
    if not args.yes:
        answer = input(
            f"This will create an MCP token scoped to project '{args.project}' and write "
            f"{repo_dir / MCP_CONFIG_FILENAME} and "
            f"{repo_dir / PROJECT_TOML_DIR / PROJECT_TOML_FILENAME}. Continue? [y/N] "
        )
        if answer.strip().lower() not in ("y", "yes"):
            print("Aborted.")
            return

    settings = CoreSettings()
    bridge = LocalContextBridge(settings)
    try:
        owner = bridge.ensure_local_owner()
        actor = Actor(kind="user", user_id=owner.id)
        result = install(
            bridge, actor,
            slug=args.project, repo_dir=repo_dir, data_dir=settings.data_dir,
            client=args.client, permission=args.permission,
        )  # fmt: skip
    finally:
        bridge.close()

    print(f"Wrote {result.mcp_json_path}")
    print(f"Wrote {result.project_toml_path}")
    print(f"Token {result.token_id} stored in {credentials.credentials_path(settings.data_dir)}")


if __name__ == "__main__":
    main()
