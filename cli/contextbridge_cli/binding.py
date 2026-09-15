"""Project binding for the ``cb`` CLI (PLAN §16.2-16.3): which project a command acts on, and how
to build the ``ContextBridgePort`` + owning ``Actor`` to call it with.

``cb`` in **local mode** always runs as the local owner - it is a trusted process on the same
machine as the database, exactly like ``mcp_install.main()`` already is for ``cb mcp install``
(PLAN §15.9's own "honest limit" note). It never needs an API token of its own there; only
``cb mcp install``/``cb token`` mint tokens for *other* processes to use.

``cb`` in **cloud mode** (PLAN §19 Phase 19) is a genuine network client instead: it builds a
``RemoteContextBridge`` from ``CONTEXTBRIDGE_API_URL``/``CONTEXTBRIDGE_API_TOKEN`` (the same
env-var bootstrap style ``CONTEXTBRIDGE_PROJECT`` already uses below) — a project-scoped-or-wider
API token a human mints once from the signed-in web UI (``Settings > Tokens``) and exports into
their shell, not something ``cb`` itself can mint the way it mints local MCP tokens.
"""

from __future__ import annotations

import contextlib
import os
import tomllib
from collections.abc import Iterator
from pathlib import Path

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.remote import RemoteContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.settings import CoreSettings

PROJECT_TOML_DIR = ".contextbridge"
PROJECT_TOML_FILENAME = "project.toml"
PROJECT_TOML = Path(PROJECT_TOML_DIR) / PROJECT_TOML_FILENAME
ENV_PROJECT = "CONTEXTBRIDGE_PROJECT"
ENV_API_URL = "CONTEXTBRIDGE_API_URL"
ENV_API_TOKEN = "CONTEXTBRIDGE_API_TOKEN"
# A syntactically valid but never-authoritative id: RemoteContextBridge ignores the `actor` every
# ContextBridgePort method takes positionally (the real one is resolved server-side from the
# bearer token baked into the client at construction time), so this placeholder is never read for
# anything - not even logged, since Remote's own methods never forward it into a request body.
_REMOTE_PLACEHOLDER_USER_ID = "usr_" + "0" * 26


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
    bridge: ContextBridgePort, *, explicit_slug: str | None, cwd: Path | None = None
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


def _open_remote_bridge() -> RemoteContextBridge:
    api_url = os.environ.get(ENV_API_URL)
    token = os.environ.get(ENV_API_TOKEN)
    if not api_url or not token:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            "Cloud mode (CB_MODE=cloud) needs CONTEXTBRIDGE_API_URL and CONTEXTBRIDGE_API_TOKEN "
            "set - mint a token from the web UI (Settings > Tokens) and export both.",
        )
    return RemoteContextBridge(api_url, token)


@contextlib.contextmanager
def open_bridge(settings: CoreSettings | None = None) -> Iterator[ContextBridgePort]:
    settings = settings or CoreSettings()
    if settings.mode == "cloud":
        remote = _open_remote_bridge()
        try:
            yield remote
        finally:
            remote.close()
        return
    local = LocalContextBridge(settings)
    try:
        yield local
    finally:
        local.close()


def owner_actor(bridge: ContextBridgePort) -> Actor:
    if isinstance(bridge, RemoteContextBridge):
        return Actor(kind="user", user_id=_REMOTE_PLACEHOLDER_USER_ID)
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)
