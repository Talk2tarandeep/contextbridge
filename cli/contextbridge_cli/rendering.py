"""Rich rendering for ``cb`` (PLAN §16.1: "render the result with Rich"). Pure presentation - no
port calls and no business logic here, so every command can share one set of renderers.
"""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from contextbridge_core.schema.conflicts import ConflictView
from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent
from contextbridge_core.schema.diff import ContextDiff
from contextbridge_core.schema.imports import ProposalView
from contextbridge_core.schema.live import GitStateSummary, ProjectContext, QualityReport
from contextbridge_core.schema.merge import ProposedChange
from contextbridge_core.schema.snapshot import VersionMeta

console = Console()
err_console = Console(stderr=True)

_PRIORITY_STYLE = {"critical": "bold red", "high": "yellow", "medium": "cyan", "low": "dim"}
_CLASS_STYLE = {
    "AUTO": "green",
    "REVIEW": "yellow",
    "CONFLICT": "bold red",
    "SKIP": "dim",
    "QUARANTINE": "bold magenta",
}


def priority_text(priority: str) -> Text:
    return Text(priority, style=_PRIORITY_STYLE.get(priority, ""))


def render_quality(quality: QualityReport) -> None:
    table = Table(title=f"Quality: {quality.score}/100", show_lines=False)
    table.add_column("Dimension")
    table.add_column("Score", justify="right")
    table.add_column("Reasons")
    for dimension in quality.dimensions:
        reasons = "; ".join(dimension.reasons) if dimension.reasons else ""
        table.add_row(dimension.name, str(dimension.score), reasons)
    console.print(table)
    if quality.penalty:
        console.print(f"[dim]Live penalty applied: -{quality.penalty}[/dim]")


def render_git_state(git: GitStateSummary | None) -> None:
    if git is None:
        console.print("[dim]No repository linked to this project.[/dim]")
        return
    branch = git.branch or "(detached)"
    header = f"{branch} @ {git.head_sha or '?'}"
    if git.ahead or git.behind:
        header += f"  (+{git.ahead or 0}/-{git.behind or 0})"
    console.print(Panel(header, title="Git"))
    counts = git.counts
    console.print(
        f"staged={counts.staged} unstaged={counts.unstaged} "
        f"untracked={counts.untracked} conflicted={counts.conflicted}"
    )
    if git.recent_commits:
        table = Table(title="Recent commits")
        table.add_column("SHA")
        table.add_column("Subject")
        for commit in git.recent_commits:
            table.add_row(commit.sha[:10], commit.subject)
        console.print(table)
    if git.findings:
        table = Table(title="Findings")
        table.add_column("Severity")
        table.add_column("Code")
        table.add_column("Message")
        for finding in git.findings:
            style = {"error": "bold red", "warning": "yellow", "info": "dim"}[finding.severity]
            table.add_row(Text(finding.severity, style=style), finding.code, finding.message)
        console.print(table)
    if git.is_stale:
        console.print("[yellow]This Git snapshot is stale - run 'cb git sync'.[/yellow]")


def render_project_summary(ctx: ProjectContext) -> None:
    meta = ctx.meta
    live = ctx.live
    lines = [
        f"Project: {meta.project_name} ({meta.project_slug})",
        f"Version: {meta.version}  Quality: {live.quality.score}/100",
    ]
    if live.current_task_id is not None:
        task = next((t for t in ctx.content.tasks if t.id == live.current_task_id), None)
        if task is not None:
            lines.append(f"Current task: {task.title} [{live.current_task_id}]")
    if ctx.content.project.goal.text:
        lines.append(f"Goal: {ctx.content.project.goal.text}")
    if live.open_conflicts:
        lines.append(f"[bold red]{len(live.open_conflicts)} unresolved conflict(s)[/bold red]")
    if live.pending_proposals:
        lines.append(f"[yellow]{live.pending_proposals} pending proposal(s)[/yellow]")
    console.print(Panel("\n".join(lines), title="Status"))
    render_git_state(live.git)


def render_items(section: str, items: list[Any]) -> None:
    table = Table(title=section)
    table.add_column("id")
    table.add_column("priority")
    for column in _SECTION_COLUMNS.get(section, ("summary",)):
        table.add_column(column)
    if not items:
        console.print(f"[dim]{section}: (empty)[/dim]")
        return
    for item in items:
        values = [_field_summary(item, column) for column in _SECTION_COLUMNS.get(section, ())]
        table.add_row(item.id, priority_text(item.priority), *values)
    console.print(table)


def render_content_section(content: ContextContent, section: str) -> None:
    render_items(section, content.section(section))  # type: ignore[arg-type]


_SECTION_COLUMNS: dict[str, tuple[str, ...]] = {
    "tasks": ("title", "status"),
    "decisions": ("key", "decision", "status"),
    "failed_attempts": ("attempt", "outcome"),
    "bugs": ("title", "severity", "status"),
    "requirements": ("text", "status"),
    "constraints": ("text", "category", "status"),
    "current_state": ("text", "status"),
    "next_actions": ("text", "status"),
    "preferences": ("text", "status"),
    "tech_stack": ("name", "category", "version"),
    "important_files": ("path", "purpose"),
}


def _field_summary(item: Any, field: str) -> str:
    value = getattr(item, field, None)
    if value is None:
        return ""
    return str(value)


def render_full_content(content: ContextContent) -> None:
    if content.project.goal.text:
        console.print(Panel(content.project.goal.text, title="Goal"))
    if content.project.description.text:
        console.print(Panel(content.project.description.text, title="Description"))
    for section in ITEM_SECTIONS:
        render_content_section(content, section)


def render_versions(versions: list[VersionMeta]) -> None:
    table = Table(title="Versions")
    table.add_column("version", justify="right")
    table.add_column("created_at")
    table.add_column("source")
    table.add_column("agent")
    table.add_column("message")
    for meta in versions:
        table.add_row(
            str(meta.version),
            meta.created_at.isoformat(),
            meta.source_kind,
            meta.agent or "",
            meta.message or "",
        )
    console.print(table)


def _diff_line(change: str, item_id: str) -> str:
    return f"  {change} {item_id}"


def render_diff(diff: ContextDiff) -> None:
    if diff.is_empty():
        console.print("[dim]No changes.[/dim]")
        return
    for name, section in diff.sections.items():
        if section.is_empty():
            continue
        console.print(f"[bold]{name}[/bold]")
        for item_id in section.added:
            console.print(f"[green]{_diff_line('+', item_id)}[/green]")
        for item_id in section.removed:
            console.print(f"[red]{_diff_line('-', item_id)}[/red]")
        for item_diff in section.modified:
            console.print(f"[yellow]{_diff_line('~', item_diff.id)}[/yellow]")
            if item_diff.status_change is not None:
                before, after = item_diff.status_change
                console.print(f"      status: {before} -> {after}")
            for field_change in item_diff.changed_fields:
                console.print(f"      {field_change.field}: {field_change.before!r} -> "
                              f"{field_change.after!r}")  # fmt: skip
    for document_name, document in diff.documents.items():
        if document.status == "unchanged":
            continue
        console.print(f"[bold]{document_name}[/bold]: {document.status}")


def render_proposal(proposal: ProposalView) -> None:
    counts = proposal.counts
    console.print(
        f"Proposal {proposal.id}: AUTO={counts.auto} REVIEW={counts.review} "
        f"CONFLICT={counts.conflict} SKIP={counts.skipped} QUARANTINE={counts.quarantined}"
    )
    by_class: dict[str, list[ProposedChange]] = {}
    for change in proposal.changes:
        by_class.setdefault(change.cls, []).append(change)
    for cls in ("QUARANTINE", "CONFLICT", "REVIEW", "AUTO", "SKIP"):
        changes = by_class.get(cls)
        if not changes:
            continue
        table = Table(title=cls, title_style=_CLASS_STYLE.get(cls, ""))
        table.add_column("id")
        table.add_column("section")
        table.add_column("message")
        for change in changes:
            table.add_row(change.id, change.section, change.message)
        console.print(table)


def render_conflicts(conflicts: list[ConflictView]) -> None:
    if not conflicts:
        console.print("[dim]No conflicts.[/dim]")
        return
    table = Table(title="Conflicts")
    table.add_column("id")
    table.add_column("kind")
    table.add_column("status")
    table.add_column("existing")
    table.add_column("incoming")
    for conflict in conflicts:
        table.add_row(
            conflict.id,
            conflict.kind,
            conflict.status,
            str(conflict.existing_value),
            str(conflict.incoming_value),
        )
    console.print(table)
