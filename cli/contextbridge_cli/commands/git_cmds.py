"""``cb git status`` / ``cb git sync`` (PLAN §11, §16.3).

PLAN §16.3 writes this as ``cb git [sync]`` (bare ``cb git`` showing status). Typer's group-level
vs subcommand-level option parsing makes a shared ``--project`` ambiguous between "before" and
"after" the optional subcommand name, so this is two explicit subcommands instead - one extra word
to type, no ambiguity about which ``--project`` a flag belongs to.
"""

from __future__ import annotations

import typer

from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import render_git_state

app = typer.Typer(help="Git verification (PLAN §11).")


@app.command("status")
@handle_errors
def status(project: str | None = PROJECT_OPTION) -> None:
    """Show the last synced Git state and its findings."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        state = bridge.get_git_state(actor, project_id)
    render_git_state(state)


@app.command("sync")
@handle_errors
def sync(project: str | None = PROJECT_OPTION) -> None:
    """Sync the linked repository's Git state now (at most once per 10 seconds)."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        state = bridge.sync_git(actor, project_id)
    render_git_state(state)
