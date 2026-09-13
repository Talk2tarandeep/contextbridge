"""``apply_ops``: the one pure function through which content changes (PLAN §10.1, §10.2 step 5).

It works on a plain Python copy of the content (``ContextContent.model_dump(mode="python")``), so
partially-applied ops never trip ``ContextContent``'s own validators; the whole result is validated
once, at the end, by reconstructing it. Each touched or added item is *also* validated on its own
as it is built, so a bad field is reported against the item that has it, not against the batch.

Provenance and ids are computed here, never accepted from the caller (``_reject_protected``): a
caller supplying its own ``id`` or forging ``provenance`` would defeat both ID assignment (ADR-003)
and the audit trail. The one exception is ``UnarchiveItem``, whose ``fields`` are, by construction,
the item's own recorded history (Phase 7 restore reads them from an old version's snapshot).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from pydantic import ValidationError

from contextbridge_core.domain.normalize import simple_norm
from contextbridge_core.domain.priority import recompute_priorities
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.ids import new_id
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.io import describe_validation_error
from contextbridge_core.schema.items import (
    Bug,
    Constraint,
    Decision,
    FailedAttempt,
    ImportantFile,
    ItemBase,
    NextAction,
    Preference,
    Requirement,
    StateNote,
    Task,
    TechStackItem,
)
from contextbridge_core.schema.ops import (
    STATUS_SECTIONS,
    AddItem,
    ArchiveItem,
    ContextOp,
    SetDocument,
    SetItemStatus,
    SetPriority,
    SupersedeDecision,
    UnarchiveItem,
    UpdateItemFields,
)
from contextbridge_core.schema.primitives import AgentKind, Priority, SourceKind

SECTION_ITEM_CLASS: Final[dict[str, type[ItemBase]]] = {
    "tech_stack": TechStackItem,
    "requirements": Requirement,
    "constraints": Constraint,
    "current_state": StateNote,
    "next_actions": NextAction,
    "preferences": Preference,
    "tasks": Task,
    "decisions": Decision,
    "failed_attempts": FailedAttempt,
    "bugs": Bug,
    "important_files": ImportantFile,
}
NOTE_SECTIONS: Final = frozenset(
    {"requirements", "constraints", "current_state", "next_actions", "preferences"}
)
PROTECTED_FIELDS: Final = frozenset(
    {"id", "provenance", "priority", "priority_locked", "superseded_by"}
)


@dataclass(frozen=True)
class OpContext:
    """Who is making this change, computed once by the caller and threaded through every op in
    one commit (PLAN §10.2)."""

    version: int  # the version number being created (head_number + 1)
    now: datetime
    source_kind: SourceKind
    session_id: str | None = None
    agent: AgentKind | None = None
    evidence: str | None = None


# ------------------------------------------------------------------ small helpers


def _reject_protected(fields: dict[str, Any]) -> None:
    forbidden = sorted(PROTECTED_FIELDS & fields.keys())
    if forbidden:
        names = ", ".join(forbidden)
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            f"these fields are set automatically and cannot be provided directly: {names}",
        )


def _new_provenance(ctx: OpContext) -> dict[str, Any]:
    return {
        "created_in_version": ctx.version,
        "updated_in_version": ctx.version,
        "source_kind": ctx.source_kind,
        "session_id": ctx.session_id,
        "agent": ctx.agent,
        "evidence": ctx.evidence,
        "created_at": ctx.now,
        "updated_at": ctx.now,
    }


def _touch_provenance(existing: dict[str, Any] | None, ctx: OpContext) -> dict[str, Any]:
    base = existing or _new_provenance(ctx)
    return {
        **base,
        "updated_in_version": ctx.version,
        "source_kind": ctx.source_kind,
        "session_id": ctx.session_id,
        "agent": ctx.agent,
        "evidence": ctx.evidence,
        "updated_at": ctx.now,
    }


def _item_index(data: dict[str, Any], section: str, item_id: str) -> int:
    for index, row in enumerate(data[section]):
        if row["id"] == item_id:
            return index
    return -1


def _require_item(data: dict[str, Any], section: str, item_id: str) -> tuple[int, dict[str, Any]]:
    index = _item_index(data, section, item_id)
    if index < 0:
        raise ContextBridgeError(
            ErrorCode.NOT_FOUND, f"No item {item_id!r} in section '{section}'."
        )
    return index, data[section][index]


def _require_section(section: str) -> None:
    if section not in SECTION_ITEM_CLASS:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, f"'{section}' is not a valid item section."
        )


def _build_item(section: str, merged: dict[str, Any]) -> ItemBase:
    try:
        return SECTION_ITEM_CLASS[section](**merged)
    except ValidationError as exc:
        problems = describe_validation_error(exc)
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, "; ".join(problems), details={"problems": problems}
        ) from exc


def _prepare_fields(
    section: str, merged: dict[str, Any], ctx: OpContext, *, status_touched: bool
) -> None:
    """Per-section defaults so a caller need not compute timestamps that follow directly from a
    status (§6.5's paired columns: a task's ``completed_at`` iff ``done``, and so on)."""
    if section == "tasks":
        if status_touched:
            merged["status_changed_at"] = ctx.now
        else:
            merged.setdefault("status_changed_at", ctx.now)
        if merged.get("status") == "done":
            if merged.get("completed_at") is None:
                merged["completed_at"] = ctx.now
        else:
            merged["completed_at"] = None
        if merged.get("status") == "blocked":
            if not merged.get("blocked_reason"):
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR,
                    "blocked_reason is required when a task's status is 'blocked'.",
                )
        else:
            merged["blocked_reason"] = None
    elif section == "bugs":
        merged.setdefault("status", "open")
        if merged.get("status") != "open":
            if merged.get("resolved_at") is None:
                merged["resolved_at"] = ctx.now
        else:
            merged["resolved_at"] = None
    elif section == "decisions":
        merged.setdefault("status", "active")
        merged.setdefault("decided_at", ctx.now)
        decision_text = merged.get("decision")
        if not merged.get("value_norm") and isinstance(decision_text, str):
            merged["value_norm"] = simple_norm(decision_text)
    elif section in NOTE_SECTIONS:
        merged.setdefault("status", "active")


# ------------------------------------------------------------------ one handler per op kind


def _apply_add(
    data: dict[str, Any], op: AddItem, ctx: OpContext, hints: dict[str, Priority]
) -> None:
    _require_section(op.section)
    _reject_protected(op.fields)
    item_cls = SECTION_ITEM_CLASS[op.section]
    merged = {
        **op.fields,
        "id": new_id(item_cls.ID_PREFIX),
        "priority": "low",
        "priority_locked": False,
        "provenance": _new_provenance(ctx),
    }
    _prepare_fields(op.section, merged, ctx, status_touched=True)
    item = _build_item(op.section, merged)
    data[op.section].append(item.model_dump(mode="python"))
    if op.priority_hint is not None:
        hints[item.id] = op.priority_hint


def _apply_update(
    data: dict[str, Any], op: UpdateItemFields, ctx: OpContext, hints: dict[str, Priority]
) -> None:
    _require_section(op.section)
    _reject_protected(op.fields)
    index, existing = _require_item(data, op.section, op.id)
    merged = {
        **existing,
        **op.fields,
        "id": op.id,
        "priority": existing["priority"],
        "priority_locked": existing["priority_locked"],
        "provenance": _touch_provenance(existing.get("provenance"), ctx),
    }
    _prepare_fields(op.section, merged, ctx, status_touched="status" in op.fields)
    item = _build_item(op.section, merged)
    data[op.section][index] = item.model_dump(mode="python")
    if op.priority_hint is not None:
        hints[item.id] = op.priority_hint


def _apply_set_status(
    data: dict[str, Any], op: SetItemStatus, ctx: OpContext, hints: dict[str, Priority]
) -> None:
    if op.section not in STATUS_SECTIONS:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, f"'{op.section}' items have no status field."
        )
    _reject_protected(op.extra)
    index, existing = _require_item(data, op.section, op.id)
    merged = {
        **existing,
        **op.extra,
        "status": op.status,
        "id": op.id,
        "priority": existing["priority"],
        "priority_locked": existing["priority_locked"],
        "provenance": _touch_provenance(existing.get("provenance"), ctx),
    }
    _prepare_fields(op.section, merged, ctx, status_touched=True)
    item = _build_item(op.section, merged)
    data[op.section][index] = item.model_dump(mode="python")
    if op.priority_hint is not None:
        hints[item.id] = op.priority_hint


def _apply_archive(data: dict[str, Any], op: ArchiveItem) -> None:
    _require_section(op.section)
    index, _existing = _require_item(data, op.section, op.id)
    del data[op.section][index]


def _apply_unarchive(data: dict[str, Any], op: UnarchiveItem, ctx: OpContext) -> None:
    _require_section(op.section)
    if _item_index(data, op.section, op.id) >= 0:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, f"{op.id} is already present in '{op.section}'."
        )
    merged = {**op.fields, "id": op.id}
    merged["provenance"] = _touch_provenance(merged.get("provenance"), ctx)
    item = _build_item(op.section, merged)
    data[op.section].append(item.model_dump(mode="python"))


def _document_is_empty(field: str, value: dict[str, Any]) -> bool:
    if field in ("goal", "description"):
        return not value.get("text")
    if field == "architecture":
        return not value.get("summary") and not value.get("components")
    return not any(value.get(key) for key in ("runtimes", "services", "env_var_names", "notes"))


def _apply_set_document(data: dict[str, Any], op: SetDocument, ctx: OpContext) -> None:
    _reject_protected(op.value)
    if op.field in ("goal", "description"):
        existing_provenance = data["project"][op.field].get("provenance")
    else:
        existing_provenance = data[op.field].get("provenance")
    # TextField/Architecture/Environment require provenance to be None while empty (§7.4).
    provenance = (
        None
        if _document_is_empty(op.field, op.value)
        else _touch_provenance(existing_provenance, ctx)
    )
    new_value = {**op.value, "provenance": provenance}
    if op.field in ("goal", "description"):
        data["project"][op.field] = new_value
    else:
        data[op.field] = new_value


def _apply_supersede(data: dict[str, Any], op: SupersedeDecision, ctx: OpContext) -> None:
    index, old = _require_item(data, "decisions", op.old_id)
    if old["status"] != "active":
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            f"decision {op.old_id} is not active, so it cannot be superseded.",
        )
    _reject_protected(op.new_fields)

    retired = {
        **old,
        "status": "superseded",
        "provenance": _touch_provenance(old.get("provenance"), ctx),
    }
    data["decisions"][index] = _build_item("decisions", retired).model_dump(mode="python")

    new_fields = dict(op.new_fields)
    new_fields.setdefault("key", old["key"])
    if new_fields["key"] != old["key"]:
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR,
            "a superseding decision must keep the same key as the decision it supersedes.",
        )
    new_fields["supersedes"] = op.old_id
    new_fields.setdefault("status", "active")
    merged = {
        **new_fields,
        "id": new_id("dec"),
        "priority": "low",
        "priority_locked": False,
        "provenance": _new_provenance(ctx),
    }
    _prepare_fields("decisions", merged, ctx, status_touched=True)
    new_item = _build_item("decisions", merged)
    data["decisions"].append(new_item.model_dump(mode="python"))


def _apply_set_priority(data: dict[str, Any], op: SetPriority) -> None:
    _require_section(op.section)
    index, existing = _require_item(data, op.section, op.id)
    data[op.section][index] = {**existing, "priority": op.priority, "priority_locked": op.lock}


_HANDLERS: Final = {
    AddItem: lambda data, op, ctx, hints: _apply_add(data, op, ctx, hints),
    UpdateItemFields: lambda data, op, ctx, hints: _apply_update(data, op, ctx, hints),
    SetItemStatus: lambda data, op, ctx, hints: _apply_set_status(data, op, ctx, hints),
    ArchiveItem: lambda data, op, ctx, hints: _apply_archive(data, op),
    UnarchiveItem: lambda data, op, ctx, hints: _apply_unarchive(data, op, ctx),
    SetDocument: lambda data, op, ctx, hints: _apply_set_document(data, op, ctx),
    SupersedeDecision: lambda data, op, ctx, hints: _apply_supersede(data, op, ctx),
    SetPriority: lambda data, op, ctx, hints: _apply_set_priority(data, op),
}


def _dump_without_provenance(model: Any) -> dict[str, Any]:
    result: dict[str, Any] = model.model_dump(mode="json", exclude={"provenance"})
    return result


def _revert_untouched_provenance(before: ContextContent, after: ContextContent) -> None:
    """Undo a provenance touch that turned out not to change anything (invariant I7: a commit
    whose content is otherwise identical must still hash identically, so it is rejected as
    ``NO_CHANGES`` rather than silently recording a version with nothing in it)."""
    before_items = {item.id: item for item in before.iter_items()}
    for item in after.iter_items():
        previous = before_items.get(item.id)
        if previous is not None and _dump_without_provenance(previous) == _dump_without_provenance(
            item
        ):
            item.provenance = previous.provenance

    document_pairs = (
        (before.project.goal, after.project.goal),
        (before.project.description, after.project.description),
        (before.architecture, after.architecture),
        (before.environment, after.environment),
    )
    for old_doc, new_doc in document_pairs:
        if _dump_without_provenance(old_doc) == _dump_without_provenance(new_doc):
            new_doc.provenance = old_doc.provenance


def apply_ops(content: ContextContent, ops: Sequence[ContextOp], ctx: OpContext) -> ContextContent:
    """Apply every op in order and return the resulting content. Pure: ``content`` is not mutated.

    Raises ``ContextBridgeError`` (``VALIDATION_ERROR`` or ``NOT_FOUND``) on the first problem.
    """
    data = content.model_dump(mode="python")
    hints: dict[str, Priority] = {}
    for op in ops:
        handler = _HANDLERS.get(type(op))
        if handler is None:  # pragma: no cover - the discriminated union rules this out
            raise TypeError(f"unhandled context op {op!r}")
        handler(data, op, ctx, hints)
    try:
        result = ContextContent(**data)
    except ValidationError as exc:
        problems = describe_validation_error(exc)
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, "; ".join(problems), details={"problems": problems}
        ) from exc
    recompute_priorities(result, hints)
    _revert_untouched_provenance(content, result)
    return result
