"""Typer option objects shared across command modules, so every command resolves ``--project`` the
same way (PLAN §16.2-16.3)."""

from __future__ import annotations

import typer

PROJECT_OPTION = typer.Option(
    None,
    "--project",
    help="Project slug (default: CONTEXTBRIDGE_PROJECT, or .contextbridge/project.toml)",
)
