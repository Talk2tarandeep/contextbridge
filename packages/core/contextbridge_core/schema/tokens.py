"""API token DTOs (PLAN §14.1, §15.4, §16.2, §18.4).

A token authenticates a non-interactive client (CLI or MCP) instead of a browser session. MCP
tokens are always project-scoped, with only ``read`` or ``propose`` permission (enforced by the
``mcp_scoped`` and ``mcp_permission`` CHECK constraints on ``api_tokens``, and re-checked here so a
bad request gets a clear ``VALIDATION_ERROR`` instead of a raw constraint violation).
"""

from typing import Literal, Self

from pydantic import Field, model_validator

from contextbridge_core.schema.auth import TokenPermission
from contextbridge_core.schema.primitives import (
    CBModel,
    ItemId,
    Text100,
    UTCDateTime,
    expect_prefix,
)

TokenClientKind = Literal["cli", "mcp", "other"]


class TokenCreateRequest(CBModel):
    name: Text100
    client_kind: TokenClientKind = "other"
    scope_project_id: ItemId | None = None
    permission: TokenPermission = "read"
    # None: never expires. A token an agent can use unattended is worth capping by default in the
    # UI/CLI, but the core itself has no opinion on how long is too long.
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.scope_project_id, "prj", "scope_project_id")
        if self.client_kind == "mcp":
            if self.scope_project_id is None:
                raise ValueError("an mcp token must have scope_project_id set")
            if self.permission not in ("read", "propose"):
                raise ValueError("an mcp token's permission must be 'read' or 'propose'")
        return self


class TokenSummary(CBModel):
    id: ItemId
    name: Text100
    prefix: str
    client_kind: TokenClientKind
    scope_project_id: ItemId | None = None
    permission: TokenPermission
    expires_at: UTCDateTime | None = None
    last_used_at: UTCDateTime | None = None
    revoked_at: UTCDateTime | None = None
    created_at: UTCDateTime

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.id, "tok", "id")
        expect_prefix(self.scope_project_id, "prj", "scope_project_id")
        return self


class TokenCreated(CBModel):
    """The raw token is only ever returned here, once, at creation time."""

    token: str = Field(repr=False)
    summary: TokenSummary
