"""``cb init``, ``cb status``, ``cb doctor``, ``cb server`` (PLAN §16.3)."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import typer
from pydantic import ValidationError

from contextbridge_cli.binding import (
    open_bridge,
    owner_actor,
    resolve_project_id,
    write_project_toml,
)
from contextbridge_cli.errors import handle_errors
from contextbridge_cli.options import PROJECT_OPTION
from contextbridge_cli.rendering import console, err_console, render_project_summary
from contextbridge_core import credentials
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.project import ProjectCreateRequest
from contextbridge_core.settings import CoreSettings

app = typer.Typer(help="Bootstrap, status and diagnostics.")

GITIGNORE_ENTRIES = (".contextbridge/*.local.*", ".contextbridge/handoff*")


def _default_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-")
    if len(slug) < 2:
        slug = "project"
    return slug[:63]


def _maybe_update_gitignore(repo_dir: Path, *, assume_yes: bool) -> None:
    gitignore_path = repo_dir / ".gitignore"
    existing = gitignore_path.read_text(encoding="utf-8") if gitignore_path.is_file() else ""
    missing = [entry for entry in GITIGNORE_ENTRIES if entry not in existing]
    if not missing:
        return
    if not assume_yes:
        console.print(f"Add {', '.join(missing)} to {gitignore_path}?")
        if not typer.confirm("Update .gitignore?", default=True):
            return
    suffix = "" if not existing or existing.endswith("\n") else "\n"
    addition = suffix + "\n".join(missing) + "\n"
    gitignore_path.write_text(existing + addition, encoding="utf-8")
    console.print(f"Updated {gitignore_path}")


@app.command()
@handle_errors
def init(
    path: Path = typer.Argument(Path("."), help="Repository directory to bind"),
    name: str | None = typer.Option(None, help="Project name"),
    slug: str | None = typer.Option(None, help="Project slug (letters, digits, hyphens)"),
    yes: bool = typer.Option(False, "--yes", help="Don't ask for confirmation"),
) -> None:
    """Create a ContextBridge project and bind this repository to it."""
    repo_dir = path.resolve()
    if not repo_dir.is_dir():
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, f"{repo_dir} is not a directory.")
    project_toml = repo_dir / ".contextbridge" / "project.toml"
    if project_toml.is_file():
        err_console.print(f"[yellow]{repo_dir} is already bound (see {project_toml}).[/yellow]")
        raise typer.Exit(code=1)

    resolved_name = name or (
        typer.prompt("Project name", default=repo_dir.name) if not yes else repo_dir.name
    )
    resolved_slug = slug or (
        typer.prompt("Project slug", default=_default_slug(resolved_name))
        if not yes
        else _default_slug(resolved_name)
    )

    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project = bridge.create_project(
            actor,
            ProjectCreateRequest(name=resolved_name, slug=resolved_slug, repo_path=str(repo_dir)),
        )
    write_project_toml(repo_dir, project_id=project.id, slug=project.slug)
    _maybe_update_gitignore(repo_dir, assume_yes=yes)
    console.print(f"[green]Created project '{project.name}' ({project.slug}).[/green]")
    console.print(f"Bound {repo_dir} to it via .contextbridge/project.toml.")


@app.command()
@handle_errors
def status(project: str | None = PROJECT_OPTION) -> None:
    """Show the project's current context and Git state."""
    with open_bridge() as bridge:
        actor = owner_actor(bridge)
        project_id = resolve_project_id(bridge, explicit_slug=project)
        ctx = bridge.get_context(actor, project_id)
    render_project_summary(ctx)


@app.command()
@handle_errors
def server(
    port: int | None = typer.Option(None, help="Bind port (default: API_PORT, or 8787)"),
) -> None:
    """Start the local API (and, once built, the dashboard), printing a one-time sign-in link.

    A thin subprocess wrapper around ``python -m contextbridge_api.manage serve`` - a process
    boundary, not an import, so it does not cross the adapter-independence contract. Local mode
    only ever binds 127.0.0.1 (PLAN §18.8); there is no ``--host`` to override that.
    """
    args = [sys.executable, "-m", "contextbridge_api.manage", "serve"]
    if port is not None:
        args += ["--port", str(port)]
    result = subprocess.run(args, check=False)
    raise typer.Exit(code=result.returncode)


@dataclass
class _Check:
    name: str
    ok: bool
    detail: str
    severity: str = "error"  # "error" or "warning" when not ok


def _check_python() -> _Check:
    ok = sys.version_info >= (3, 12)
    return _Check("Python >= 3.12", ok, sys.version.split()[0])


def _check_git() -> _Check:
    found = shutil.which("git")
    return _Check(
        "git installed", found is not None, found or "not found on PATH", severity="warning"
    )


def _check_credentials_permissions(data_dir: Path) -> _Check:
    path = credentials.credentials_path(data_dir)
    if not path.is_file():
        return _Check("credentials.toml permissions", True, "no credentials file yet")
    mode = stat.S_IMODE(path.stat().st_mode)
    ok = mode == 0o600
    return _Check(
        "credentials.toml permissions", ok, oct(mode), severity="warning" if not ok else "error"
    )


def _check_provider_keys() -> _Check:
    configured = [
        name
        for name, value in (("ANTHROPIC_API_KEY", os.environ.get("ANTHROPIC_API_KEY")),
                             ("OPENAI_API_KEY", os.environ.get("OPENAI_API_KEY")))
        if value
    ]  # fmt: skip
    detail = ", ".join(configured) if configured else "none set (heuristic provider only)"
    return _Check("LLM provider keys", True, detail)


@app.command()
def doctor(project: str | None = PROJECT_OPTION) -> None:
    """Run environment and data-integrity checks."""
    settings = CoreSettings()
    checks = [_check_python(), _check_git(), _check_credentials_permissions(settings.data_dir),
              _check_provider_keys()]  # fmt: skip

    try:
        with open_bridge(settings) as bridge:
            actor = owner_actor(bridge)
            checks.append(_Check("local database", True, str(settings.data_dir)))
            try:
                project_id = resolve_project_id(bridge, explicit_slug=project)
            except ContextBridgeError as exc:
                checks.append(_Check("project binding", False, exc.message, severity="warning"))
            else:
                try:
                    ctx = bridge.get_context(actor, project_id)
                except ValidationError as exc:
                    checks.append(_Check("head content integrity", False, str(exc)))
                except ContextBridgeError as exc:
                    checks.append(_Check("head content integrity", False, exc.message))
                else:
                    checks.append(
                        _Check("head content integrity", True, f"version {ctx.meta.version}")
                    )
    except Exception as exc:
        checks.append(_Check("local database", False, str(exc)))

    worst_error = False
    for check in checks:
        if check.ok:
            console.print(f"[green]OK[/green]   {check.name}: {check.detail}")
        elif check.severity == "warning":
            console.print(f"[yellow]WARN[/yellow] {check.name}: {check.detail}")
        else:
            console.print(f"[bold red]FAIL[/bold red] {check.name}: {check.detail}")
            worst_error = True
    if worst_error:
        raise typer.Exit(code=10)
