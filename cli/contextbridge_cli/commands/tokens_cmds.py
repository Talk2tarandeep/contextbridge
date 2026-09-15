"""``cb token list|create|revoke`` (PLAN §15.4, §16.3)."""

from __future__ import annotations

import typer
from rich.table import Table

from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import console
from contextbridge_core.schema.auth import TokenPermission
from contextbridge_core.schema.tokens import TokenClientKind, TokenCreateRequest

app = typer.Typer(help="API tokens (PLAN §15.4).")


@app.command("list")
@handle_errors
def list_tokens() -> None:
    """List every API token."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        tokens = bridge.list_tokens(actor)
    table = Table(title="Tokens")
    table.add_column("id")
    table.add_column("name")
    table.add_column("kind")
    table.add_column("permission")
    table.add_column("scope")
    table.add_column("revoked")
    for token in tokens:
        table.add_row(
            token.id, token.name, token.client_kind, token.permission,
            token.scope_project_id or "(any)", "yes" if token.revoked_at else "no",
        )  # fmt: skip
    console.print(table)


@app.command("create")
@handle_errors
def create(
    name: str,
    client_kind: TokenClientKind = typer.Option("other", "--client-kind"),
    permission: TokenPermission = typer.Option("read", "--permission"),
    project: str | None = PROJECT_OPTION,
    expires_in_days: int | None = typer.Option(None, help="Expire after this many days"),
) -> None:
    """Create an API token. The raw token is only ever shown once."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        scope_project_id = resolve_project_id(bridge, explicit_slug=project) if project else None
        created = bridge.create_token(
            actor,
            TokenCreateRequest(
                name=name, client_kind=client_kind, scope_project_id=scope_project_id,
                permission=permission, expires_in_days=expires_in_days,
            ),
        )  # fmt: skip
    console.print(f"[green]Created token {created.summary.id}.[/green]")
    console.print(f"[bold]{created.token}[/bold]")
    console.print("[yellow]This is shown once - store it now.[/yellow]")


@app.command("revoke")
@handle_errors
def revoke(token_id: str) -> None:
    """Revoke an API token."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        bridge.revoke_token(actor, token_id)
    console.print(f"[green]Revoked {token_id}.[/green]")
