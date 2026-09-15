"""ContextBridge command line adapter (``cb``).

A thin adapter (ADR-001): each command parses arguments, calls one ``ContextBridgePort``
method, and renders the result. It may not import core internals (enforced by import-linter).
``app.py`` is the Typer application (PLAN §16, Phase 14); ``commands/`` holds one module per
command group; ``mcp_install.py`` is ``cb mcp install``'s real body, built in Phase 13 ahead of
that app (PLAN §19 Phase 13's own Build note).
"""

__version__ = "0.1.0"
