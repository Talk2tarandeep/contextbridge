"""``cb save [FILE|-] [--agent] [--label] [--ended-at] [--yes]`` (PLAN §9, §16.3).

Runs the same pipeline an import always runs (``start_import`` -> ``run_import_job`` ->
``get_proposal`` -> ``apply_proposal``) synchronously, since a CLI invocation is already one
blocking call - there is no polling client to report progress to, unlike the web UI's job queue.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import typer

from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import console, err_console, render_proposal
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.imports import (
    ApplyProposalRequest,
    ConflictChoice,
    ImportCreateRequest,
    ImportProviderChoice,
    ProposalView,
)
from contextbridge_core.schema.primitives import AgentKind
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest

app = typer.Typer(help="Import a conversation.")


def _parse_ended_at(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, f"--ended-at is not a valid ISO 8601 timestamp: {exc}"
        ) from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _read_source(file: str) -> tuple[str, str | None]:
    if file == "-":
        return sys.stdin.read(), None
    path = Path(file)
    if not path.is_file():
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, f"{path} does not exist.")
    return path.read_text(encoding="utf-8"), path.name


def _interactive_review(proposal: ProposalView) -> tuple[list[str], dict[str, ConflictChoice]]:
    selected: list[str] = []
    conflict_choices: dict[str, ConflictChoice] = {}

    autos = [change for change in proposal.changes if change.cls == "AUTO"]
    if autos and typer.confirm(f"Apply all {len(autos)} AUTO change(s)?", default=True):
        selected.extend(change.id for change in autos)

    for change in proposal.changes:
        if change.cls == "REVIEW":
            console.print(f"[yellow]REVIEW[/yellow] {change.section}: {change.message}")
            if typer.confirm("  Apply this change?", default=False):
                selected.append(change.id)
        elif change.cls == "CONFLICT":
            console.print(f"[bold red]CONFLICT[/bold red] {change.section}: {change.message}")
            console.print(f"  existing: {change.before}")
            console.print(f"  incoming: {change.after}")
            choice = typer.prompt(
                "  Resolution (defer/keep_existing/accept_incoming)", default="defer"
            )
            if choice not in ("defer", "keep_existing", "accept_incoming"):
                console.print(
                    "  [dim]Custom resolutions aren't supported from 'cb save' - "
                    "use 'cb conflicts resolve' afterwards, or the web UI. Deferring.[/dim]"
                )
                choice = "defer"
            if choice != "defer":
                conflict_choices[change.id] = ConflictChoice(choice=choice)
        elif change.cls == "QUARANTINE":
            console.print(
                f"[bold magenta]QUARANTINE[/bold magenta] {change.section}: {change.message}"
            )
            console.print(
                "  [dim]Never applied interactively - pass --release-quarantine <id> "
                "to override deliberately.[/dim]"
            )
    return selected, conflict_choices


@app.command()
@handle_errors
def save(
    file: str = typer.Argument("-", help="File to import, or '-' for stdin"),
    agent: AgentKind | None = typer.Option(None, help="Which agent produced this conversation"),
    label: str | None = typer.Option(None, help="Session label (with --agent)"),
    ended_at: str | None = typer.Option(
        None, "--ended-at", help="ISO 8601, e.g. 2026-09-15T10:00:00Z"
    ),
    provider: ImportProviderChoice = typer.Option("auto"),
    consent: bool = typer.Option(False, help="Consent to send text to a third-party provider"),
    yes: bool = typer.Option(False, "--yes", help="Non-interactive: auto-apply AUTO changes only"),
    release_quarantine: list[str] = typer.Option(
        [], "--release-quarantine", help="Quarantined change ids to apply anyway"
    ),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Import a conversation, review the proposal, and apply the changes you choose."""
    raw_text, filename = _read_source(file)
    ended_at_dt = _parse_ended_at(ended_at)

    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)

        session_id = None
        if agent is not None:
            session = bridge.create_session(
                actor, project_id,
                SessionCreateRequest(agent=agent, label=label or "Import via cb save"),
            )  # fmt: skip
            session_id = session.id
            if ended_at_dt is not None:
                bridge.update_session(
                    actor, project_id, session_id, SessionUpdateRequest(ended_at=ended_at_dt)
                )

        result = bridge.start_import(
            actor, project_id,
            ImportCreateRequest(
                raw_text=raw_text, source_kind="paste" if file == "-" else "file",
                filename=filename, conversation_ended_at=ended_at_dt, provider=provider,
                session_id=session_id, consent=consent,
            ),
        )  # fmt: skip
        bridge.run_import_job(result.import_id, result.job_id, raw_text)
        imp = bridge.get_import(actor, project_id, result.import_id)

        if imp.status == "failed":
            err_console.print(f"[bold red]Import failed:[/bold red] {imp.error_message}")
            raise typer.Exit(code=7 if (imp.error_code or "").startswith("LLM") else 10)
        if imp.proposal_id is None:
            console.print("[dim]Nothing to propose from that conversation.[/dim]")
            return

        proposal = bridge.get_proposal(actor, project_id, imp.proposal_id)
        render_proposal(proposal)

        if yes:
            selected = [change.id for change in proposal.changes if change.cls == "AUTO"]
            conflict_choices: dict[str, ConflictChoice] = {}
        else:
            selected, conflict_choices = _interactive_review(proposal)
        for change_id in release_quarantine:
            if change_id not in selected:
                selected.append(change_id)

        if not selected and not conflict_choices:
            console.print("[dim]Nothing selected to apply. It stays a pending proposal.[/dim]")
            return

        apply_result = bridge.apply_proposal(
            actor, project_id, imp.proposal_id,
            ApplyProposalRequest(
                selected_change_ids=selected, released_quarantine_ids=list(release_quarantine),
                conflict_choices=conflict_choices,
            ),
        )  # fmt: skip
    console.print(f"[green]Applied. New version: {apply_result.version}.[/green]")
