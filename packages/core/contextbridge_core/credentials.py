"""Local credential storage for project-scoped API tokens (PLAN §15.4, §16.2).

``~/.contextbridge/credentials.toml`` (mode 0600), keyed by project id. Shared by the MCP and CLI
adapters — both need the exact same file format and the same file-permission discipline, and the
two adapters may not import each other's code (import-linter's independence contract) — so this
lives at the top of ``contextbridge_core`` instead of being duplicated in either one. It is
extended into the ``CLAUDE.md`` adapter import allowlist alongside ``port``, ``schema``, ``errors``,
``settings``, ``observability`` and ``local`` for exactly this reason. Pure path/format helpers
only: no database access, no business logic.
"""

import os
import stat
import tomllib
from pathlib import Path

import tomli_w

CREDENTIALS_FILENAME = "credentials.toml"


def credentials_path(data_dir: Path) -> Path:
    return data_dir / CREDENTIALS_FILENAME


def read_token(data_dir: Path, project_id: str) -> str | None:
    path = credentials_path(data_dir)
    if not path.is_file():
        return None
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    tokens = data.get("tokens")
    token = tokens.get(project_id) if isinstance(tokens, dict) else None
    return token if isinstance(token, str) else None


def write_token(data_dir: Path, project_id: str, token: str) -> Path:
    """Merge-write: keeps any other projects' tokens already in the file. Always ends at mode
    0600, whether the file is new or already existed with looser permissions."""
    path = credentials_path(data_dir)
    tokens: dict[str, str] = {}
    if path.is_file():
        existing = tomllib.loads(path.read_text(encoding="utf-8"))
        if isinstance(existing.get("tokens"), dict):
            tokens = dict(existing["tokens"])
    tokens[project_id] = token

    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(tomli_w.dumps({"tokens": tokens}).encode("utf-8"))
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        os.chmod(path, 0o600)  # tighten permissions if the file already existed looser
    return path
