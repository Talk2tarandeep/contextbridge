"""``cb tasks|decisions|failures|bugs [add|list|...]`` (PLAN §16.3).

The bracket options in PLAN §16.3 ("add|done|start|list") are illustrative, not identical across
entities: tasks have a five-value status (pending/active/blocked/done/dropped), bugs have their own
three-value status (open/resolved/wontfix), and failed attempts have no status field at all (only
``outcome``, set once at creation). Each sub-app below exposes the add/list/status-transition
commands that actually make sense for its entity's real schema (``schema/items.py``), on top of the
one shared, generic apply path (``AddItem``/``SetItemStatus`` -> ``commit_context``) every other
write in ContextBridge already uses.
"""

from __future__ import annotations

from typing import Any

import typer

from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import console, render_items
from contextbridge_core.schema.ops import AddItem, SetItemStatus
from contextbridge_core.schema.primitives import Priority, SectionName

tasks_app = typer.Typer(help="Tasks.")
decisions_app = typer.Typer(help="Decisions.")
failures_app = typer.Typer(help="Failed attempts.")
bugs_app = typer.Typer(help="Bugs.")


def _add(
    project: str | None, section: SectionName, fields: dict[str, Any], priority: Priority | None
) -> None:
    clean_fields = {key: value for key, value in fields.items() if value is not None}
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        ctx = bridge.get_context(actor, project_id)
        op = AddItem(section=section, fields=clean_fields, priority_hint=priority)
        result = bridge.commit_context(
            actor, project_id, base_version=ctx.meta.version, ops=[op], source_kind="manual"
        )
    console.print(f"[green]Added to {section} (version {result.version}).[/green]")


def _set_status(
    project: str | None,
    section: SectionName,
    item_id: str,
    status: str,
    extra: dict[str, Any] | None = None,
) -> None:
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        ctx = bridge.get_context(actor, project_id)
        op = SetItemStatus(section=section, id=item_id, status=status, extra=extra or {})
        result = bridge.commit_context(
            actor, project_id, base_version=ctx.meta.version, ops=[op], source_kind="manual"
        )
    console.print(f"[green]{item_id} -> {status} (version {result.version}).[/green]")


def _list(project: str | None, section: SectionName, status_filter: str | None) -> None:
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        ctx = bridge.get_context(actor, project_id)
    items = ctx.content.section(section)
    if status_filter is not None:
        items = [item for item in items if getattr(item, "status", None) == status_filter]
    render_items(section, items)


# ------------------------------------------------------------------ tasks


@tasks_app.command("add")
@handle_errors
def tasks_add(
    title: str,
    description: str | None = typer.Option(None),
    status: str = typer.Option("pending"),
    blocked_reason: str | None = typer.Option(None),
    priority: Priority | None = typer.Option(None, "--priority"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Add a task."""
    fields = {
        "title": title,
        "description": description,
        "status": status,
        "blocked_reason": blocked_reason,
    }
    _add(project, "tasks", fields, priority)


@tasks_app.command("start")
@handle_errors
def tasks_start(item_id: str, project: str | None = PROJECT_OPTION) -> None:
    """Mark a task active."""
    _set_status(project, "tasks", item_id, "active")


@tasks_app.command("done")
@handle_errors
def tasks_done(item_id: str, project: str | None = PROJECT_OPTION) -> None:
    """Mark a task done."""
    _set_status(project, "tasks", item_id, "done")


@tasks_app.command("list")
@handle_errors
def tasks_list(
    status: str | None = typer.Option(None, help="Filter by status"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """List tasks."""
    _list(project, "tasks", status)


# ------------------------------------------------------------------ decisions


@decisions_app.command("add")
@handle_errors
def decisions_add(
    key: str,
    decision: str,
    reason: str | None = typer.Option(None),
    priority: Priority | None = typer.Option(None, "--priority"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Record a decision."""
    _add(project, "decisions", {"key": key, "decision": decision, "reason": reason}, priority)


@decisions_app.command("revert")
@handle_errors
def decisions_revert(item_id: str, project: str | None = PROJECT_OPTION) -> None:
    """Mark a decision reverted (superseding a decision with a new one isn't supported by the
    CLI yet - use the web UI for that)."""
    _set_status(project, "decisions", item_id, "reverted")


@decisions_app.command("list")
@handle_errors
def decisions_list(
    status: str | None = typer.Option(None, help="Filter by status"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """List decisions."""
    _list(project, "decisions", status)


# ------------------------------------------------------------------ failed attempts


@failures_app.command("add")
@handle_errors
def failures_add(
    attempt: str,
    outcome: str = typer.Option("rejected"),
    reason: str | None = typer.Option(None),
    recommendation: str | None = typer.Option(None),
    related_task_id: str | None = typer.Option(None),
    priority: Priority | None = typer.Option(None, "--priority"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Record a failed attempt (so it isn't repeated)."""
    _add(
        project, "failed_attempts",
        {
            "attempt": attempt, "outcome": outcome, "reason": reason,
            "recommendation": recommendation, "related_task_id": related_task_id,
        },
        priority,
    )  # fmt: skip


@failures_app.command("list")
@handle_errors
def failures_list(project: str | None = PROJECT_OPTION) -> None:
    """List failed attempts."""
    _list(project, "failed_attempts", None)


# ------------------------------------------------------------------ bugs


@bugs_app.command("add")
@handle_errors
def bugs_add(
    title: str,
    severity: str = typer.Option("medium"),
    description: str | None = typer.Option(None),
    reproduction: str | None = typer.Option(None),
    priority: Priority | None = typer.Option(None, "--priority"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Report a bug."""
    fields = {
        "title": title,
        "severity": severity,
        "description": description,
        "reproduction": reproduction,
    }
    _add(project, "bugs", fields, priority)


@bugs_app.command("done")
@handle_errors
def bugs_done(item_id: str, project: str | None = PROJECT_OPTION) -> None:
    """Mark a bug resolved."""
    _set_status(project, "bugs", item_id, "resolved")


@bugs_app.command("wontfix")
@handle_errors
def bugs_wontfix(item_id: str, project: str | None = PROJECT_OPTION) -> None:
    """Mark a bug wontfix."""
    _set_status(project, "bugs", item_id, "wontfix")


@bugs_app.command("list")
@handle_errors
def bugs_list(
    status: str | None = typer.Option(None, help="Filter by status"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """List bugs."""
    _list(project, "bugs", status)
