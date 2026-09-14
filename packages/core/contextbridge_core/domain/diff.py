"""Semantic diff and restore (PLAN §10.3, §10.4). Both are pure, deterministic functions: same
inputs, same output, no I/O.

``summarize_changes`` (Phase 5) is the per-section *count* stored on every version, used for the
badge-sized ``ChangeSummary`` in ``ContextService.commit``. ``diff`` is the full field-level shape
``GET /diff`` and ``GET /changes`` return. ``ops_from_diff`` reuses the exact same "what actually
differs" logic to build the ``ContextOp``s that turn one content into the other — that is what
restore commits, through the ordinary ``ContextService.commit`` path (PLAN §10.4).
"""

from typing import Any, Final, Literal

from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent
from contextbridge_core.schema.diff import (
    ContextDiff,
    DocumentDiff,
    FieldChange,
    ItemDiff,
    SectionDiff,
)
from contextbridge_core.schema.ops import (
    ArchiveItem,
    ContextOp,
    SetDocument,
    UnarchiveItem,
    UpdateItemFields,
)
from contextbridge_core.schema.primitives import SectionName

DocumentName = Literal["goal", "description", "architecture", "environment"]
_DOCUMENTS: Final[tuple[DocumentName, ...]] = ("goal", "description", "architecture", "environment")

# Provenance is always ignored (it records *when* and *by whom*, not *what*). A few sections also
# have derived fields that are recomputed from other fields on every write, so comparing them would
# report a change where none is meaningful (PLAN §10.3).
_DEFAULT_IGNORED: Final = frozenset({"provenance"})
_SECTION_IGNORED: Final[dict[str, frozenset[str]]] = {
    "decisions": frozenset({"provenance", "value_norm", "superseded_by"}),
}
# Fields `ops_from_diff` never puts back into an `UpdateItemFields`/`UnarchiveItem` payload: they
# are either computed by the core (`id`, `provenance`, `superseded_by`) or a human's own pin that a
# restore should not silently move (`priority`, `priority_locked` are *kept* only on unarchive,
# where the fields are "the item's own recorded history", not a fresh edit — PLAN §10.1).
_UPDATE_EXCLUDED_FIELDS: Final = frozenset(
    {"id", "provenance", "priority", "priority_locked", "superseded_by"}
)


def _ignored_fields(section: str) -> frozenset[str]:
    return _SECTION_IGNORED.get(section, _DEFAULT_IGNORED)


def _item_map(content: ContextContent, section: SectionName) -> dict[str, dict[str, Any]]:
    return {item.id: item.model_dump(mode="json") for item in content.section(section)}


def _differs(section: str, before: dict[str, Any], after: dict[str, Any]) -> bool:
    ignore = _ignored_fields(section)
    keys = (before.keys() | after.keys()) - ignore
    return any(before.get(key) != after.get(key) for key in keys)


def _document_dump(name: DocumentName, content: ContextContent) -> dict[str, Any]:
    document = {
        "goal": content.project.goal,
        "description": content.project.description,
        "architecture": content.architecture,
        "environment": content.environment,
    }[name]
    return document.model_dump(mode="json", exclude={"provenance"})


def _is_empty_document(name: DocumentName, dump: dict[str, Any]) -> bool:
    if name in ("goal", "description"):
        return not dump.get("text")
    if name == "architecture":
        return not dump.get("summary") and not dump.get("components")
    return not any(dump.get(key) for key in ("runtimes", "services", "env_var_names", "notes"))


def summarize_changes(before: ContextContent, after: ContextContent) -> dict[str, Any]:
    """The per-section *count* stored on every version (PLAN §10.2 step 8), driving the UI's
    change badges. See ``diff`` for the full field-level shape."""
    sections: dict[str, dict[str, int]] = {}
    headline: list[str] = []

    for section in ITEM_SECTIONS:
        old_items, new_items = _item_map(before, section), _item_map(after, section)
        added = new_items.keys() - old_items.keys()
        removed = old_items.keys() - new_items.keys()
        modified = {
            item_id
            for item_id in old_items.keys() & new_items.keys()
            if _differs(section, old_items[item_id], new_items[item_id])
        }
        if added or removed or modified:
            sections[section] = {
                "added": len(added),
                "removed": len(removed),
                "modified": len(modified),
            }
        if added:
            headline.append(f"+{len(added)} {section}")
        if removed:
            headline.append(f"-{len(removed)} {section}")
        if modified:
            headline.append(f"{len(modified)} {section} modified")

    documents: dict[str, str] = {}
    for name in _DOCUMENTS:
        old_dump, new_dump = _document_dump(name, before), _document_dump(name, after)
        if old_dump == new_dump:
            documents[name] = "unchanged"
        elif _is_empty_document(name, old_dump):
            documents[name] = "set"
        else:
            documents[name] = "modified"
        if documents[name] != "unchanged":
            headline.append(f"{name} {documents[name]}")

    return {
        "sections": sections,
        "documents": documents,
        "headline": headline or ["no summarized changes"],
    }


# ------------------------------------------------------------------ full diff (PLAN §10.3)


def _item_diff(
    section: str, item_id: str, before: dict[str, Any], after: dict[str, Any]
) -> ItemDiff | None:
    ignore = _ignored_fields(section)
    keys = sorted((before.keys() | after.keys()) - ignore)
    changed = [
        FieldChange(field=key, before=before.get(key), after=after.get(key))
        for key in keys
        if before.get(key) != after.get(key)
    ]
    if not changed:
        return None
    status_change: tuple[str, str] | None = None
    remaining: list[FieldChange] = []
    for change in changed:
        if change.field == "status":
            status_change = (change.before, change.after)
        else:
            remaining.append(change)
    return ItemDiff(id=item_id, status_change=status_change, changed_fields=remaining)


def diff(
    a: ContextContent,
    b: ContextContent,
    *,
    from_version: int | None = None,
    to_version: int | None = None,
) -> ContextDiff:
    """PLAN §10.3: the full field-level diff, a *net* change between ``a`` and ``b``. Pure."""
    sections: dict[SectionName, SectionDiff] = {}
    for section in ITEM_SECTIONS:
        old_items, new_items = _item_map(a, section), _item_map(b, section)
        added = sorted(new_items.keys() - old_items.keys())
        removed = sorted(old_items.keys() - new_items.keys())
        modified = [
            item_diff
            for item_id in sorted(old_items.keys() & new_items.keys())
            if (item_diff := _item_diff(section, item_id, old_items[item_id], new_items[item_id]))
            is not None
        ]
        sections[section] = SectionDiff(added=added, removed=removed, modified=modified)

    documents: dict[DocumentName, DocumentDiff] = {}
    for name in _DOCUMENTS:
        old_dump, new_dump = _document_dump(name, a), _document_dump(name, b)
        old_empty, new_empty = (
            _is_empty_document(name, old_dump),
            _is_empty_document(name, new_dump),
        )
        if old_dump == new_dump:
            status: Literal["unchanged", "set", "cleared", "modified"] = "unchanged"
        elif new_empty:
            status = "cleared"
        elif old_empty:
            status = "set"
        else:
            status = "modified"
        is_text = name in ("goal", "description")
        before_value = old_dump.get("text") if is_text else old_dump
        after_value = new_dump.get("text") if is_text else new_dump
        documents[name] = DocumentDiff(status=status, before=before_value, after=after_value)

    return ContextDiff(
        from_version=from_version, to_version=to_version, sections=sections, documents=documents
    )


# ------------------------------------------------------------------ restore (PLAN §10.4)


def ops_from_diff(a: ContextContent, b: ContextContent) -> list[ContextOp]:
    """The ``ContextOp``s that turn ``a`` into ``b``, using ``UnarchiveItem``/``ArchiveItem`` so
    restored items keep their original ids (PLAN §10.4). An item unchanged between ``a`` and ``b``
    gets no op at all, so its provenance is never touched — which is what lets a restore to a
    version with nothing but *removed* items reproduce that version's exact content hash."""
    ops: list[ContextOp] = []
    for section in ITEM_SECTIONS:
        old_items, new_items = _item_map(a, section), _item_map(b, section)
        for item_id in sorted(old_items.keys() - new_items.keys()):
            ops.append(
                ArchiveItem(section=section, id=item_id, reason="Restored to an earlier version.")
            )
        for item_id in sorted(new_items.keys() - old_items.keys()):
            fields = {key: value for key, value in new_items[item_id].items() if key != "id"}
            ops.append(UnarchiveItem(section=section, id=item_id, fields=fields))
        for item_id in sorted(old_items.keys() & new_items.keys()):
            if not _differs(section, old_items[item_id], new_items[item_id]):
                continue
            fields = {
                key: value
                for key, value in new_items[item_id].items()
                if key not in _UPDATE_EXCLUDED_FIELDS
            }
            ops.append(UpdateItemFields(section=section, id=item_id, fields=fields))

    for name in _DOCUMENTS:
        old_dump, new_dump = _document_dump(name, a), _document_dump(name, b)
        if old_dump != new_dump:
            ops.append(SetDocument(field=name, value=new_dump))
    return ops
