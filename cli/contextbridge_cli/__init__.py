"""ContextBridge command line adapter (``cb``).

A thin adapter (ADR-001): each command parses arguments, calls one ``ContextBridgePort``
method, and renders the result. It may not import core internals (enforced by import-linter).
The commands arrive in Phase 14.
"""

__version__ = "0.1.0"
