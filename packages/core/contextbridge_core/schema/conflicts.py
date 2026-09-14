"""Conflicts: the wire format for the §9.9 lifecycle and its API (PLAN §14.1)."""

from typing import Any, Literal

from pydantic import Field, JsonValue

from contextbridge_core.schema.primitives import (
    CBModel,
    ConflictKind,
    ItemId,
    Text40,
    Text120,
    Text280,
    Text500,
    UTCDateTime,
)

ConflictStatus = Literal["unresolved", "kept_existing", "accepted_incoming", "custom", "dismissed"]


class ConflictView(CBModel):
    id: ItemId
    kind: ConflictKind
    entity_type: Text40
    entity_id: ItemId | None = None
    entity_key: Text120 | None = None
    existing_value: JsonValue
    incoming_value: JsonValue
    incoming_evidence: Text280 | None = None
    status: ConflictStatus
    resolution_note: Text500 | None = None
    detected_at_version: int = Field(ge=1)
    resolved_in_version: int | None = Field(default=None, ge=1)
    created_at: UTCDateTime
    resolved_at: UTCDateTime | None = None


class ResolveConflictRequest(CBModel):
    choice: Literal["keep_existing", "accept_incoming", "custom"]
    custom_value: dict[str, Any] | None = None
    note: Text500 | None = None
