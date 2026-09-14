"""ContextBridge MCP adapter (PLAN §15, ADR-009).

A thin adapter (ADR-001): tool, resource and prompt declarations that call ``ContextBridgePort``.
It may not import core internals (enforced by import-linter). ``__main__.main`` (also installed as
the ``contextbridge-mcp`` console script) is the stdio entry point; ``binding.py`` resolves which
project the process is bound to; ``server.py`` builds the ``MCPServer``.
"""

__version__ = "0.1.0"
