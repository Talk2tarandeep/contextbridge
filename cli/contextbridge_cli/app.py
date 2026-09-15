"""The ``cb`` Typer application (PLAN §16): each command parses arguments, builds a
``LocalContextBridge``, calls exactly one ``ContextBridgePort`` method, and renders the result with
Rich (§16.1). Command bodies live in ``commands/*`` - this module only wires them together.

Flat command groups (``project``, ``context_cmds``, ``save_cmds``, ``handoff_cmds``) are merged
straight onto the root app with ``add_typer(module.app)`` and no ``name=``, so e.g. ``cb status``
stays top-level rather than becoming ``cb project status``. Grouped commands (tasks, decisions,
failures, bugs, conflicts, git, mcp, token) are mounted with an explicit ``name=``, matching
PLAN §16.3's ``cb tasks add`` / ``cb git sync`` / ``cb mcp install`` / ``cb token create`` shape.
"""

from __future__ import annotations

import typer

from contextbridge_cli.commands import (
    conflicts_cmds,
    context_cmds,
    demo_cmds,
    entities,
    git_cmds,
    handoff_cmds,
    mcp_cmds,
    project,
    save_cmds,
    tokens_cmds,
)

app = typer.Typer(
    name="cb",
    help="ContextBridge: move your work, not your explanation.",
    pretty_exceptions_enable=False,
    add_completion=False,
    no_args_is_help=True,
)

app.add_typer(project.app)
app.add_typer(context_cmds.app)
app.add_typer(save_cmds.app)
app.add_typer(handoff_cmds.app)
app.add_typer(demo_cmds.app)

app.add_typer(entities.tasks_app, name="tasks")
app.add_typer(entities.decisions_app, name="decisions")
app.add_typer(entities.failures_app, name="failures")
app.add_typer(entities.bugs_app, name="bugs")
app.add_typer(conflicts_cmds.app, name="conflicts")
app.add_typer(git_cmds.app, name="git")
app.add_typer(mcp_cmds.app, name="mcp")
app.add_typer(tokens_cmds.app, name="token")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
