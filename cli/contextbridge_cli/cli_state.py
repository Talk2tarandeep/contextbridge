"""CLI-only local files (PLAN §16.2): ``~/.contextbridge/config.toml`` (mode, default target,
default budget) and ``~/.contextbridge/state.toml`` ("last seen version" per project).

Unlike ``credentials.toml`` (``contextbridge_core.credentials``), neither file is read by the MCP
server or the API, so both live entirely inside this adapter rather than in core - there is no
independence-contract reason to share them. Neither holds a secret, so (unlike credentials.toml)
mode 0600 is not required.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import tomli_w

CONFIG_FILENAME = "config.toml"
STATE_FILENAME = "state.toml"


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    return data


def _write_toml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(tomli_w.dumps(data), encoding="utf-8")


def read_config(data_dir: Path) -> dict[str, Any]:
    return _read_toml(data_dir / CONFIG_FILENAME)


def default_target(data_dir: Path) -> str | None:
    value = read_config(data_dir).get("default_target")
    return value if isinstance(value, str) else None


def default_budget_tokens(data_dir: Path) -> int | None:
    value = read_config(data_dir).get("default_budget_tokens")
    return value if isinstance(value, int) else None


def set_defaults(
    data_dir: Path, *, target: str | None = None, budget_tokens: int | None = None
) -> None:
    path = data_dir / CONFIG_FILENAME
    data = _read_toml(path)
    if target is not None:
        data["default_target"] = target
    if budget_tokens is not None:
        data["default_budget_tokens"] = budget_tokens
    _write_toml(path, data)


def get_last_seen(data_dir: Path, project_id: str) -> int | None:
    versions = _read_toml(data_dir / STATE_FILENAME).get("last_seen")
    value = versions.get(project_id) if isinstance(versions, dict) else None
    return value if isinstance(value, int) else None


def set_last_seen(data_dir: Path, project_id: str, version: int) -> None:
    path = data_dir / STATE_FILENAME
    data = _read_toml(path)
    versions = dict(data.get("last_seen") or {})
    versions[project_id] = version
    data["last_seen"] = versions
    _write_toml(path, data)
