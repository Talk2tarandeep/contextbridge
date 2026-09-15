"""``cb edit``'s YAML round-trip (PLAN §16.3: ``get_context`` -> YAML in ``$EDITOR`` ->
``ops_from_edit`` -> ``apply_ops``).

``apply_ops`` itself is core-only (adapters may not import ``contextbridge_core.domain``); what
this module builds is the list of ``ContextOp``s a diff between the original and the edited YAML
implies, which the CLI then sends through the ordinary ``commit_context`` port call - the exact
same path ``cb tasks add`` and the web UI's inline edit use.

One real gap, called out where it is checked: a *new* architecture component needs a ``cmp_``-
prefixed id, and only ``domain.ids.new_id`` (core-only, like ``apply_ops``) can mint one safely.
Existing components stay fully editable; adding one is refused with a clear message rather than
guessing an id from the CLI side.
"""

from __future__ import annotations

from typing import Any

import yaml

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent
from contextbridge_core.schema.documents import Architecture, Environment
from contextbridge_core.schema.ops import (
    AddItem,
    ArchiveItem,
    ContextOp,
    SetDocument,
    UpdateItemFields,
)
from contextbridge_core.schema.primitives import SectionName

EDIT_HEADER = """\
# ContextBridge context - edit and save to commit (PLAN §16.3 'cb edit').
#
# - goal / description: plain text.
# - architecture.components: existing components may be edited freely; adding a NEW component
#   is not supported here yet (it needs a system-assigned id) - use the web UI for that.
# - Every item section is a list of mappings. An entry with no 'id' is added as a new item.
#   Removing an entry archives that item. Changing a field updates it.
# - Fields you don't recognize on an item come straight from its schema; leave them as they are
#   if you don't mean to change them.
"""


def _architecture_to_editable(architecture: Architecture) -> dict[str, Any]:
    return {
        "summary": architecture.summary,
        "components": [component.model_dump(mode="json") for component in architecture.components],
    }


def _environment_to_editable(environment: Environment) -> dict[str, Any]:
    return environment.model_dump(mode="json", exclude={"provenance"})


def dump_content_for_edit(content: ContextContent) -> str:
    doc: dict[str, Any] = {
        "goal": content.project.goal.text,
        "description": content.project.description.text,
        "architecture": _architecture_to_editable(content.architecture),
        "environment": _environment_to_editable(content.environment),
    }
    for section in ITEM_SECTIONS:
        doc[section] = [
            item.model_dump(mode="json", exclude={"provenance", "priority", "priority_locked"})
            for item in content.section(section)
        ]
    body = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)
    return EDIT_HEADER + "\n" + body


def parse_edited_content(text: str) -> dict[str, Any]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, f"Invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, "The edited document must be a mapping."
        )
    return data


def _ops_for_section(
    section: SectionName, original_items: list[Any], edited_items: Any
) -> list[ContextOp]:
    if edited_items is None:
        edited_items = []
    if not isinstance(edited_items, list):
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, f"'{section}' must be a list of mappings."
        )
    original_by_id: dict[str, dict[str, Any]] = {
        item.id: item.model_dump(mode="json", exclude={"provenance", "priority", "priority_locked"})
        for item in original_items
    }
    ops: list[ContextOp] = []
    seen_ids: set[str] = set()
    for entry in edited_items:
        if not isinstance(entry, dict):
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR, f"Each entry in '{section}' must be a mapping."
            )
        item_id = entry.get("id")
        fields = {key: value for key, value in entry.items() if key != "id"}
        if item_id:
            seen_ids.add(item_id)
            existing = original_by_id.get(item_id)
            if existing is None:
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Unknown id '{item_id}' in section '{section}'."
                )
            changed = {key: value for key, value in fields.items() if existing.get(key) != value}
            if changed:
                ops.append(UpdateItemFields(section=section, id=item_id, fields=changed))
        else:
            ops.append(AddItem(section=section, fields=fields))
    for item_id in original_by_id:
        if item_id not in seen_ids:
            ops.append(ArchiveItem(section=section, id=item_id))
    return ops


def ops_from_edit(original: ContextContent, edited: dict[str, Any]) -> list[ContextOp]:
    ops: list[ContextOp] = []

    edited_goal = str(edited.get("goal") or "")
    if edited_goal != original.project.goal.text:
        ops.append(SetDocument(field="goal", value={"text": edited_goal}))

    edited_description = str(edited.get("description") or "")
    if edited_description != original.project.description.text:
        ops.append(SetDocument(field="description", value={"text": edited_description}))

    edited_architecture = edited.get("architecture") or {}
    if not isinstance(edited_architecture, dict):
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, "'architecture' must be a mapping.")
    edited_components = edited_architecture.get("components") or []
    if not isinstance(edited_components, list):
        raise ContextBridgeError(
            ErrorCode.VALIDATION_ERROR, "'architecture.components' must be a list."
        )
    for component in edited_components:
        if not isinstance(component, dict) or not component.get("id"):
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR,
                "Adding a new architecture component isn't supported by 'cb edit' yet - every "
                "component must keep its existing 'id'. Use the web UI to add one.",
            )
    normalized_architecture = {
        "summary": str(edited_architecture.get("summary") or ""),
        "components": edited_components,
    }
    if normalized_architecture != _architecture_to_editable(original.architecture):
        ops.append(SetDocument(field="architecture", value=normalized_architecture))

    edited_environment = edited.get("environment") or {}
    if not isinstance(edited_environment, dict):
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, "'environment' must be a mapping.")
    normalized_environment = {
        "runtimes": edited_environment.get("runtimes") or {},
        "services": edited_environment.get("services") or [],
        "env_var_names": edited_environment.get("env_var_names") or [],
        "notes": edited_environment.get("notes") or [],
    }
    if normalized_environment != _environment_to_editable(original.environment):
        ops.append(SetDocument(field="environment", value=normalized_environment))

    for section in ITEM_SECTIONS:
        ops.extend(_ops_for_section(section, original.section(section), edited.get(section)))

    return ops
