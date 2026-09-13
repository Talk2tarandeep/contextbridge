"""ContextBridge MCP adapter.

A thin adapter (ADR-001, ADR-009): tool, resource and prompt declarations that call
``ContextBridgePort``. It may not import core internals (enforced by import-linter).
The server itself arrives in Phase 13.
"""

__version__ = "0.1.0"
