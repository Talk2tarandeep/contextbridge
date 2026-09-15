"""Audit log DTOs (PLAN §6.7, §14.1, §18.4, §19 Phase 16).

Entries are append-only and readable only by a project's owner (``Action.ADMIN``). ``actor_kind``
mirrors ``Actor.kind`` but ``AuditEntry`` is not an ``Actor``: an audit row outlives the actor that
made it (a user or token can be deleted; ``actor_user_id``/``actor_token_id`` are then NULL, not
missing rows), so the two types are kept separate on purpose.
"""

from typing import Literal, Self

from pydantic import Field, model_validator

from contextbridge_core.schema.primitives import CBModel, ItemId, Text40, UTCDateTime, expect_prefix


class AuditEntry(CBModel):
    id: ItemId
    occurred_at: UTCDateTime
    actor_kind: Literal["user", "token", "system"]
    actor_user_id: ItemId | None = None
    actor_token_id: ItemId | None = None
    project_id: ItemId | None = None
    action: Text40
    entity_type: str | None = Field(default=None, max_length=20)
    entity_id: str | None = Field(default=None, max_length=32)
    request_id: str | None = Field(default=None, max_length=40)
    ip: str | None = Field(default=None, max_length=45)
    user_agent: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.id, "aud", "id")
        expect_prefix(self.actor_user_id, "usr", "actor_user_id")
        expect_prefix(self.actor_token_id, "tok", "actor_token_id")
        expect_prefix(self.project_id, "prj", "project_id")
        return self
