"""``cb context``, ``cb edit``, ``cb log``, ``cb diff``, ``cb changes`` (PLAN §16.3)."""

from __future__ import annotations

import json

import click
import typer

from contextbridge_cli import cli_state
from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import (
    console,
    render_content_section,
    render_diff,
    render_full_content,
    render_versions,
)
from contextbridge_cli.yaml_edit import dump_content_for_edit, ops_from_edit, parse_edited_content
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.content import ITEM_SECTIONS
from contextbridge_core.settings import CoreSettings

app = typer.Typer(help="Read and edit the project's context.")


@app.command()
@handle_errors
def context(
    project: str | None = PROJECT_OPTION,
    section: str | None = typer.Option(None, help="Show only this section"),
    as_json: bool = typer.Option(False, "--json", help="Print the raw content as JSON"),
) -> None:
    """Show the project's structured context."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        ctx = bridge.get_context(actor, project_id)

    if section is not None and section not in ITEM_SECTIONS:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            f"'{section}' is not a section. Choose one of: {', '.join(ITEM_SECTIONS)}.",
        )
    if as_json:
        payload = (
            [item.model_dump(mode="json") for item in ctx.content.section(section)]
            if section is not None
            else ctx.content.model_dump(mode="json")
        )
        console.print_json(data=payload)
        return
    if section is not None:
        render_content_section(ctx.content, section)
    else:
        render_full_content(ctx.content)


@app.command()
@handle_errors
def edit(project: str | None = PROJECT_OPTION) -> None:
    """Edit the whole context as YAML in $EDITOR, then commit the difference as one version."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        ctx = bridge.get_context(actor, project_id)

        original_text = dump_content_for_edit(ctx.content)
        edited_text = click.edit(text=original_text, extension=".yaml")
        if edited_text is None or edited_text == original_text:
            console.print("[dim]No changes.[/dim]")
            return

        edited = parse_edited_content(edited_text)
        ops = ops_from_edit(ctx.content, edited)
        if not ops:
            console.print("[dim]No changes.[/dim]")
            return

        result = bridge.commit_context(
            actor, project_id, base_version=ctx.meta.version, ops=ops, source_kind="manual"
        )
    console.print(f"[green]Saved as version {result.version}.[/green]")
    console.print(json.dumps(result.change_summary, indent=2, default=str))


@app.command()
@handle_errors
def log(project: str | None = PROJECT_OPTION) -> None:
    """List every version."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        versions = bridge.list_versions(actor, project_id)
    render_versions(versions)


@app.command()
@handle_errors
def diff(
    from_version: int | None = typer.Argument(None),
    to_version: int | None = typer.Argument(None),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Show the semantic diff between two versions (default: the last two)."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        head = bridge.get_context(actor, project_id).meta.version
        resolved_to = to_version if to_version is not None else head
        resolved_from = from_version if from_version is not None else max(1, resolved_to - 1)
        result = bridge.diff_versions(actor, project_id, resolved_from, resolved_to)
    console.print(f"Diff {resolved_from} -> {resolved_to}:")
    render_diff(result)


@app.command()
@handle_errors
def changes(
    project: str | None = PROJECT_OPTION,
    since: int | None = typer.Option(None, help="Show changes since this version"),
) -> None:
    """Show what changed since you last ran this command (or --since a specific version)."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        data_dir = CoreSettings().data_dir
        if since is not None:
            since_version = since
        else:
            since_version = cli_state.get_last_seen(data_dir, project_id) or 1
        result = bridge.changes_since(actor, project_id, since_version)
        cli_state.set_last_seen(data_dir, project_id, result.to_version)
    console.print(f"Changes {result.since_version} -> {result.to_version}:")
    render_diff(result.diff)
    if result.sessions:
        console.print(f"[dim]{len(result.sessions)} session(s) since then.[/dim]")
