"""Application services: every use case, authorization check, transaction and audit entry.

The only place business rules live (ADR-001). May import the domain, schema and
infrastructure layers; never HTTP, MCP or terminal concerns.
"""
