"""Agent session request DTOs (PLAN §6.5, §14.1). Responses reuse ``schema.live.SessionSummary``.

Sessions are live state, not versioned content (§7.5): creating or renaming one does not create a
new context version.
"""

from typing import Literal

from contextbridge_core.schema.primitives import (
    AgentKind,
    BlankText2000,
    CBModel,
    Text100,
    Text200,
    UTCDateTime,
)


class SessionCreateRequest(CBModel):
    agent: AgentKind
    agent_detail: Text100 | None = None
    label: Text200
    origin: Literal["import", "mcp", "manual"] = "manual"
    started_at: UTCDateTime | None = None  # defaults to now
    summary: BlankText2000 | None = None


class SessionUpdateRequest(CBModel):
    label: Text200 | None = None
    agent_detail: Text100 | None = None
    ended_at: UTCDateTime | None = None
    summary: BlankText2000 | None = None
