"""``cb handoff``, ``cb resume``, ``cb export``, ``cb import`` (PLAN §12, §16.3)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import typer
from pydantic import ValidationError

from contextbridge_cli.binding import open_bridge, owner_actor, resolve_project_id
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import console, err_console
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.handoff import (
    HandoffCreateRequest,
    HandoffValidateRequest,
    ValidationCheck,
)
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.primitives import HandoffTarget

app = typer.Typer(help="Handoffs and portable export/import (PLAN §12).")

HANDOFF_WARNINGS_EXIT = 2


_SEVERITY_ICON = {
    "blocking": "[bold red]FAIL[/bold red]",
    "warning": "[yellow]WARN[/yellow]",
    "info": "[dim]INFO[/dim]",
}


def _print_checklist(checks: list[ValidationCheck]) -> None:
    for check in checks:
        icon = "[green]OK[/green]" if check.passed else _SEVERITY_ICON[check.severity]
        console.print(f"{icon} {check.id}: {check.message}")


def _write_or_print(text: str, out: Path | None, copy: bool) -> None:
    if out is not None:
        out.write_text(text, encoding="utf-8")
        console.print(f"[green]Wrote {out}[/green]")
        return
    if copy:
        if sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
            console.print("[green]Copied to the clipboard.[/green]")
            return
        err_console.print("[yellow]--copy is only supported on macOS; printing instead.[/yellow]")
    typer.echo(text)


@app.command()
@handle_errors
def handoff(
    target: HandoffTarget = typer.Option(..., help="claude, chatgpt, gemini, cursor, or generic"),
    budget: int | None = typer.Option(None, "--budget", help="Token budget"),
    out: Path | None = typer.Option(None, "--out", help="Write to this file instead of stdout"),
    copy: bool = typer.Option(False, "--copy", help="Copy to the clipboard (macOS only)"),
    force: bool = typer.Option(False, "--force", help="Create even if there are warnings"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Validate and create a handoff for the given target."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        validation = bridge.validate_handoff(
            actor, project_id, HandoffValidateRequest(target=target, budget_tokens=budget)
        )
        _print_checklist(validation.checks)
        if not validation.ok:
            err_console.print("[bold red]Blocking checks failed; handoff not created.[/bold red]")
            raise typer.Exit(code=HANDOFF_WARNINGS_EXIT)
        if validation.has_warnings and not force:
            err_console.print(
                "[yellow]This handoff has warnings. Pass --force to create it anyway.[/yellow]"
            )
            raise typer.Exit(code=HANDOFF_WARNINGS_EXIT)

        detail = bridge.create_handoff(
            actor, project_id,
            HandoffCreateRequest(target=target, budget_tokens=budget, override_warnings=force),
        )  # fmt: skip
    _write_or_print(detail.content_markdown, out, copy)


@app.command()
@handle_errors
def resume(
    target: HandoffTarget = typer.Option(..., help="claude, chatgpt, gemini, cursor, or generic"),
    budget: int | None = typer.Option(None, "--budget", help="Token budget"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Print a resume-project prompt without recording a handoff (an unstored preview - the same
    render ``get_project_context`` uses over MCP)."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        preview = bridge.render_context(actor, project_id, target=target, budget_tokens=budget)
    typer.echo(preview.content_markdown)


@app.command(name="export")
@handle_errors
def export_(
    out: Path | None = typer.Option(None, "--out", help="Write to this file instead of stdout"),
    project: str | None = PROJECT_OPTION,
) -> None:
    """Export the full portable ``.contextbridge.json`` package."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        package = bridge.export(actor, project_id)
    text = package.model_dump_json(indent=2)
    if out is not None:
        out.write_text(text, encoding="utf-8")
        console.print(f"[green]Wrote {out}[/green]")
    else:
        typer.echo(text)


@app.command(name="import")
@handle_errors
def import_(file: Path) -> None:
    """Validate a ``.contextbridge.json`` package.

    Applying an imported package into a project's context is not implemented yet (PLAN §16.3
    lists the command; the merge path for packages is a roadmap item, same as MCP's, per MCP.md)
    - this only checks that the file is a well-formed, non-corrupted package.
    """
    if not file.is_file():
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, f"{file} does not exist.")
    text = file.read_text(encoding="utf-8")
    try:
        package = ContextPackage.model_validate_json(text)
    except ValidationError as exc:
        err_console.print(
            f"[bold red]{file} is not a valid ContextBridge package:[/bold red]\n{exc}"
        )
        raise typer.Exit(code=1) from None
    console.print(
        f"[green]{file} is a valid package[/green]: project '{package.meta.project_name}', "
        f"version {package.meta.version}, {package.content.item_count()} item(s)."
    )
    console.print(
        "[yellow]Applying an imported package into a project isn't implemented yet - "
        "this only validated the file.[/yellow]"
    )
