"""A minimal per-section change summary (PLAN §10.3), stored on every version.

This counts additions, removals, and field-level modifications per section, and classifies each
document as unchanged, set, or modified. It is intentionally simple: the full semantic ``diff()``
with word-level document diffs, status-change detail, and the restore-driving ``ops_from_diff`` is
Phase 7's job. What is here gives every Phase 5 commit a real, honest summary that Phase 7 extends
rather than replaces.
"""

from typing import Any, Final, Literal

from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent
from contextbridge_core.schema.primitives import SectionName

_IGNORED_ITEM_FIELDS: Final = frozenset({"provenance"})
DocumentName = Literal["goal", "description", "architecture", "environment"]
_DOCUMENTS: Final[tuple[DocumentName, ...]] = ("goal", "description", "architecture", "environment")


def _item_map(content: ContextContent, section: SectionName) -> dict[str, dict[str, Any]]:
    return {item.id: item.model_dump(mode="json") for item in content.section(section)}


def _item_differs(before: dict[str, Any], after: dict[str, Any]) -> bool:
    keys = (before.keys() | after.keys()) - _IGNORED_ITEM_FIELDS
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
    sections: dict[str, dict[str, int]] = {}
    headline: list[str] = []

    for section in ITEM_SECTIONS:
        old_items, new_items = _item_map(before, section), _item_map(after, section)
        added = new_items.keys() - old_items.keys()
        removed = old_items.keys() - new_items.keys()
        modified = {
            item_id
            for item_id in old_items.keys() & new_items.keys()
            if _item_differs(old_items[item_id], new_items[item_id])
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
