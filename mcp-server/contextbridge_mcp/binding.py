"""Project binding resolution at MCP server startup (PLAN §15.3-15.4).

Order: the ``--project <slug>`` argument, then ``CONTEXTBRIDGE_PROJECT``, then
``.contextbridge/project.toml`` found by walking up from the working directory. If none names a
project, or the named project has no usable credential, the server refuses to start (PLAN §15.3):
"No ContextBridge project bound. Run `cb mcp install` in your repository."

Local mode only (ADR-009: stdio's credential is a local, project-scoped token read from the
environment) — everything here runs with the same trust as any other process on this machine
already has, per §15.9's own "honest limit" note.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from contextbridge_core import credentials
from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.schema.auth import Actor

PROJECT_TOML = Path(".contextbridge") / "project.toml"


class BindingError(RuntimeError):
    """Printed to stderr; the process then exits non-zero (PLAN §15.3)."""


@dataclass(frozen=True)
class Binding:
    project_id: str
    project_name: str
    actor: Actor


def _slug_from_args(argv: list[str]) -> str | None:
    for index, arg in enumerate(argv):
        if arg == "--project" and index + 1 < len(argv):
            return argv[index + 1]
        if arg.startswith("--project="):
            return arg.split("=", 1)[1]
    return None


def _slug_from_project_toml(start: Path) -> str | None:
    current = start.resolve()
    for directory in (current, *current.parents):
        candidate = directory / PROJECT_TOML
        if candidate.is_file():
            data = tomllib.loads(candidate.read_text(encoding="utf-8"))
            slug = data.get("slug")
            return slug if isinstance(slug, str) else None
    return None


def resolve_slug(argv: list[str], env: dict[str, str], cwd: Path) -> str | None:
    return _slug_from_args(argv) or env.get("CONTEXTBRIDGE_PROJECT") or _slug_from_project_toml(cwd)


def bind(
    port: ContextBridgePort, *, argv: list[str], env: dict[str, str], cwd: Path, data_dir: Path
) -> Binding:
    slug = resolve_slug(argv, env, cwd)
    if slug is None:
        raise BindingError(
            "No ContextBridge project bound. Run `cb mcp install` in your repository."
        )
    project_id = port.resolve_project_by_slug(slug)
    if project_id is None:
        raise BindingError(
            f"No project with slug '{slug}' was found. Run `cb mcp install` in your repository."
        )
    token = credentials.read_token(data_dir, project_id)
    if token is None:
        raise BindingError(
            f"No credential found for project '{slug}'. Run `cb mcp install` in your repository."
        )
    try:
        actor = port.authenticate_token(token)
    except ContextBridgeError as exc:
        raise BindingError(f"The stored token was rejected: {exc.message}") from exc
    if actor.scope_project_id != project_id:
        raise BindingError(
            f"The stored token for '{slug}' is scoped to a different project. "
            "Run `cb mcp install` again."
        )
    try:
        context = port.get_context(actor, project_id)
    except ContextBridgeError as exc:
        raise BindingError(f"Cannot read project '{slug}': {exc.message}") from exc
    return Binding(project_id=project_id, project_name=context.meta.project_name, actor=actor)
