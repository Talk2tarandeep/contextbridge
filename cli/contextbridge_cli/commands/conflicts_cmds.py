"""``cb conflicts [list|resolve ID --keep|--accept|--custom]`` (PLAN §9.9, §16.3)."""

from __future__ import annotations

import json

import typer

from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import console, render_conflicts
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.conflicts import ResolveConflictRequest

app = typer.Typer(help="Conflicts (PLAN §9.9).")


@app.command("list")
@handle_errors
def list_conflicts(
    status: str | None = typer.Option(None, help="Filter by status (default: unresolved)"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """List conflicts."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        conflicts = bridge.list_conflicts(actor, project_id, status or "unresolved")
    render_conflicts(conflicts)


@app.command("resolve")
@handle_errors
def resolve(
    conflict_id: str,
    keep: bool = typer.Option(False, "--keep", help="Keep the existing value"),
    accept: bool = typer.Option(False, "--accept", help="Accept the incoming value"),
    custom: str | None = typer.Option(None, "--custom", help="Resolve with this JSON value"),
    note: str | None = typer.Option(None, help="Resolution note"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Resolve a conflict: exactly one of --keep, --accept, or --custom '<json>'."""
    chosen = [flag for flag in (keep, accept, custom is not None) if flag]
    if len(chosen) != 1:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, "Pass exactly one of --keep, --accept, or --custom."
        )
    if keep:
        request = ResolveConflictRequest(choice="keep_existing", note=note)
    elif accept:
        request = ResolveConflictRequest(choice="accept_incoming", note=note)
    else:
        assert custom is not None
        try:
            custom_value = json.loads(custom)
        except json.JSONDecodeError as exc:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR, f"--custom is not valid JSON: {exc}"
            ) from exc
        request = ResolveConflictRequest(choice="custom", custom_value=custom_value, note=note)

    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        conflict = bridge.resolve_conflict(actor, project_id, conflict_id, request)
    console.print(f"[green]Conflict {conflict.id} -> {conflict.status}.[/green]")
