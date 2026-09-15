"""``cb mcp install`` (PLAN §15.4, §16.3): the Typer wrapper around ``mcp_install.install()``,
built in Phase 13 ahead of this CLI shell."""

from __future__ import annotations

from pathlib import Path

import typer

from contextbridge_cli.binding import open_bridge, owner_actor
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.mcp_install import VERIFIED_CLIENTS, install
from contextbridge_cli.rendering import console
from contextbridge_core.schema.auth import TokenPermission
from contextbridge_core.settings import CoreSettings

app = typer.Typer(help="MCP server setup (PLAN §15).")


@app.command("install")
@handle_errors
def mcp_install(
    project: str = typer.Option(..., "--project", help="Project slug to bind the server to"),
    client: str = typer.Option("claude-code", help=f"One of: {', '.join(VERIFIED_CLIENTS)}"),
    permission: TokenPermission = typer.Option("propose", help="Token permission: read or propose"),
    repo: Path = typer.Option(Path("."), help="Repository directory to write config into"),
    yes: bool = typer.Option(False, "--yes", help="Don't ask for confirmation"),
) -> None:
    """Mint a project-scoped MCP token and write .mcp.json + .contextbridge/project.toml."""
    repo_dir = repo.resolve()
    if not yes:
        console.print(
            f"This will create an MCP token scoped to project '{project}' and write "
            f"{repo_dir / '.mcp.json'} and {repo_dir / '.contextbridge' / 'project.toml'}."
        )
        if not typer.confirm("Continue?", default=False):
            console.print("Aborted.")
            raise typer.Exit(code=0)

    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        result = install(
            bridge, actor, slug=project, repo_dir=repo_dir, data_dir=CoreSettings().data_dir,
            client=client, permission=permission,
        )  # fmt: skip
    console.print(f"[green]Wrote {result.mcp_json_path}[/green]")
    console.print(f"[green]Wrote {result.project_toml_path}[/green]")
    console.print(
        f"[green]Token {result.token_id} stored in ~/.contextbridge/credentials.toml[/green]"
    )
