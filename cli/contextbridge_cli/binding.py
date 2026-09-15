"""Project binding for the ``cb`` CLI (PLAN §16.2-16.3): which project a command acts on, and how
to build the ``LocalContextBridge`` + owning ``Actor`` to call it with.

``cb`` always runs as the local owner - it is a trusted process on the same machine as the
database, exactly like ``mcp_install.main()`` already is for ``cb mcp install`` (PLAN §15.9's own
"honest limit" note). It never needs an API token of its own; only ``cb mcp install``/``cb token``
mint tokens for *other* processes to use.
"""

from __future__ import annotations

import contextlib
import os
import tomllib
from collections.abc import Iterator
from pathlib import Path

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.settings import CoreSettings

PROJECT_TOML_DIR = ".contextbridge"
PROJECT_TOML_FILENAME = "project.toml"
PROJECT_TOML = Path(PROJECT_TOML_DIR) / PROJECT_TOML_FILENAME
ENV_PROJECT = "CONTEXTBRIDGE_PROJECT"


def write_project_toml(repo_dir: Path, *, project_id: str, slug: str) -> Path:
    """Shared by ``cb init`` and ``cb mcp install`` - one format, written in one place."""
    directory = repo_dir / PROJECT_TOML_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / PROJECT_TOML_FILENAME
    path.write_text(f'project_id = "{project_id}"\nslug = "{slug}"\n', encoding="utf-8")
    return path


def _slug_from_project_toml(start: Path) -> str | None:
    current = start.resolve()
    for directory in (current, *current.parents):
        candidate = directory / PROJECT_TOML
        if candidate.is_file():
            data = tomllib.loads(candidate.read_text(encoding="utf-8"))
            slug = data.get("slug")
            return slug if isinstance(slug, str) else None
    return None


def resolve_slug(explicit: str | None, *, cwd: Path | None = None) -> str | None:
    """``--project`` > ``CONTEXTBRIDGE_PROJECT`` > walking up from ``cwd`` for
    ``.contextbridge/project.toml`` - the same order the MCP server binds with (PLAN §15.3)."""
    if explicit:
        return explicit
    from_env = os.environ.get(ENV_PROJECT)
    if from_env:
        return from_env
    return _slug_from_project_toml(cwd or Path.cwd())


def resolve_project_id(
    bridge: LocalContextBridge, *, explicit_slug: str | None, cwd: Path | None = None
) -> str:
    """Raises ``ContextBridgeError`` (exit code 1, PLAN §14.2) when no project can be resolved -
    the same error type every other command failure surfaces as, so callers need only one
    ``except`` clause."""
    slug = resolve_slug(explicit_slug, cwd=cwd)
    if slug is None:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            "No ContextBridge project bound. Run 'cb init' here, or pass --project <slug>.",
        )
    project_id = bridge.resolve_project_by_slug(slug)
    if project_id is None:
        raise ContextBridgeError(ErrorCode.NOT_FOUND, f"No project with slug '{slug}' was found.")
    return project_id


@contextlib.contextmanager
def open_bridge(settings: CoreSettings | None = None) -> Iterator[LocalContextBridge]:
    bridge = LocalContextBridge(settings or CoreSettings())
    try:
        yield bridge
    finally:
        bridge.close()


def owner_actor(bridge: LocalContextBridge) -> Actor:
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)
