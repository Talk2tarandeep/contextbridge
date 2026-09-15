"""Fixtures for Typer ``CliRunner`` tests (PLAN §19 Phase 14 acceptance (2)).

``cb`` builds its own ``CoreSettings()`` from the environment on every command (there is no
in-process bridge to hand it, unlike ``tests/conftest.py``'s ``bridge`` fixture), so these tests
point it at a fresh, isolated database and data directory through environment variables instead.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner


@pytest.fixture
def cli_repo(tmp_path: Path) -> Path:
    """An empty directory the CLI treats as "the repository" - never the real repo root, so a
    stray ``.env`` or ``.contextbridge/`` there can never leak into a test."""
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


@pytest.fixture
def cli_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, database_url: str, cli_repo: Path
) -> Iterator[Path]:
    data_dir = tmp_path / "data"
    monkeypatch.setenv("CB_DATA_DIR", str(data_dir))
    monkeypatch.setenv("CB_DATABASE_URL", database_url)
    monkeypatch.delenv("CB_JWT_SECRET", raising=False)
    monkeypatch.delenv("CONTEXTBRIDGE_PROJECT", raising=False)
    monkeypatch.chdir(cli_repo)
    yield data_dir


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()
