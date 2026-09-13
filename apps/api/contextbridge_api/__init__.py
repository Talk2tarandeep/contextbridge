"""ContextBridge REST adapter.

A thin adapter (ADR-001): it may import only ``contextbridge_core.port``, ``.schema`` and
``.errors``; the import-linter contracts in the root pyproject.toml enforce this.
The FastAPI application arrives in Phase 3.
"""

__version__ = "0.1.0"
