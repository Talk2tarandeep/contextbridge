"""Context operations: the only way content changes (PLAN §10.1).

These are DTOs — the wire format for ``POST /context/ops`` and the entity shortcut routes, and the
input type of ``domain.ops.apply_ops``. They carry no business logic: ``apply_ops`` interprets them
against an item's real schema (``schema/items.py``), which is where field-level validation happens.
"""

from typing import Annotated, Any, Final, Literal

from pydantic import Field

from contextbridge_core.schema.primitives import CBModel, ItemId, Priority, SectionName, Text500

# Sections whose item type has a ``status`` field, so ``SetItemStatus`` may target them.
# `failed_attempts` has `outcome` instead; `tech_stack` and `important_files` have neither.
STATUS_SECTIONS: Final[frozenset[str]] = frozenset(
    {
        "tasks",
        "decisions",
        "bugs",
        "requirements",
        "constraints",
        "current_state",
        "next_actions",
        "preferences",
    }
)
DOCUMENT_FIELDS: Final[frozenset[str]] = frozenset(
    {"goal", "description", "architecture", "environment"}
)


class AddItem(CBModel):
    """Add a new item. ``id``, ``provenance``, and ``priority`` are computed by the core and must
    not be supplied."""

    op: Literal["add_item"] = "add_item"
    section: SectionName
    fields: dict[str, Any]
    priority_hint: Priority | None = None


class UpdateItemFields(CBModel):
    """A partial update to an existing item. Unknown fields are rejected."""

    op: Literal["update_item_fields"] = "update_item_fields"
    section: SectionName
    id: ItemId
    fields: dict[str, Any]
    priority_hint: Priority | None = None


class SetItemStatus(CBModel):
    op: Literal["set_item_status"] = "set_item_status"
    section: SectionName
    id: ItemId
    status: str = Field(min_length=1, max_length=20)
    extra: dict[str, Any] = Field(default_factory=dict)
    priority_hint: Priority | None = None


class ArchiveItem(CBModel):
    """Soft removal: the item leaves the current content but its history is kept."""

    op: Literal["archive_item"] = "archive_item"
    section: SectionName
    id: ItemId
    reason: Text500 | None = None


class UnarchiveItem(CBModel):
    """Used by restore (Phase 7): re-adds a previously archived item with its original id and
    fields, as recorded in the version being restored."""

    op: Literal["unarchive_item"] = "unarchive_item"
    section: SectionName
    id: ItemId
    fields: dict[str, Any]


class SetDocument(CBModel):
    op: Literal["set_document"] = "set_document"
    field: Literal["goal", "description", "architecture", "environment"]
    value: dict[str, Any]


class SupersedeDecision(CBModel):
    """Replace an active decision with a new one, keeping the link between them (§9.10 Example
    1b). The new decision reuses the old one's key unless ``new_fields`` overrides it."""

    op: Literal["supersede_decision"] = "supersede_decision"
    old_id: ItemId
    new_fields: dict[str, Any]


class SetPriority(CBModel):
    """A human pins an item's priority. The rule-based floor (§8) then leaves it alone until it
    is unlocked again."""

    op: Literal["set_priority"] = "set_priority"
    section: SectionName
    id: ItemId
    priority: Priority
    lock: bool = True


ContextOp = Annotated[
    AddItem
    | UpdateItemFields
    | SetItemStatus
    | ArchiveItem
    | UnarchiveItem
    | SetDocument
    | SupersedeDecision
    | SetPriority,
    Field(discriminator="op"),
]


class CommitOpsRequest(CBModel):
    base_version: int = Field(ge=1)
    ops: list[ContextOp] = Field(min_length=1, max_length=200)
    message: Text500 | None = None


class CommitResult(CBModel):
    """The result of one commit (PLAN §14.1: ``POST /context/ops`` returns
    ``{version, change_summary}``). ``change_summary`` is a per-section add/remove/modify count; a
    typed ``ChangeSummary`` (§10.3) replaces it in Phase 7."""

    version: int = Field(ge=1)
    change_summary: dict[str, Any]


class EntityCreateRequest(CBModel):
    """Body for an entity shortcut's ``POST`` (PLAN §14.1: a thin wrapper over ``AddItem``)."""

    base_version: int = Field(ge=1)
    fields: dict[str, Any]
    message: Text500 | None = None


class EntityArchiveRequest(CBModel):
    """Body for an entity shortcut's ``POST .../{id}/archive`` (a thin wrapper over
    ``ArchiveItem``)."""

    base_version: int = Field(ge=1)
    reason: Text500 | None = None
    message: Text500 | None = None
