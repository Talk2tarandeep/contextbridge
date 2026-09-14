"""ContextBridge command line adapter (``cb``).

A thin adapter (ADR-001): each command parses arguments, calls one ``ContextBridgePort``
method, and renders the result. It may not import core internals (enforced by import-linter).
The full Typer ``cb`` app arrives in Phase 14; ``mcp_install.py`` is ``cb mcp install``'s real
body, built in Phase 13 ahead of that shell (PLAN §19 Phase 13's own Build note).
"""

__version__ = "0.1.0"
