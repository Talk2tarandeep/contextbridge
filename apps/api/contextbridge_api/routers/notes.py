"""The ``/notes`` entity shortcut (PLAN §14.1): one endpoint over the five sections that share the
``context_notes`` table (requirements, constraints, current_state, next_actions, preferences),
distinguished by ``kind`` (PLAN §6.5). Each of the five id prefixes is unique, so archiving needs
no ``kind`` — it is read from the id.
"""

from typing import Any, Final, Literal

from fastapi import APIRouter, Query

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.ops import (
    AddItem,
    ArchiveItem,
    CommitResult,
    EntityArchiveRequest,
    EntityCreateRequest,
)
from contextbridge_core.schema.primitives import SectionName

router = APIRouter(prefix="/projects/{project_id}/notes", tags=["notes"])

NoteKind = Literal["requirement", "constraint", "current_state", "next_action", "preference"]
_KIND_FILTER: Final = Query(default=None, description="Restrict the listing to one kind.")
_KIND_TO_SECTION: Final[dict[str, SectionName]] = {
    "requirement": "requirements",
    "constraint": "constraints",
    "current_state": "current_state",
    "next_action": "next_actions",
    "preference": "preferences",
}
_PREFIX_TO_SECTION: Final[dict[str, SectionName]] = {
    "req": "requirements",
    "con": "constraints",
    "st": "current_state",
    "nxt": "next_actions",
    "pref": "preferences",
}


class NoteCreateRequest(EntityCreateRequest):
    kind: NoteKind


@router.get("")
def list_notes(
    project_id: str, actor: ActorDep, port: PortDep, kind: NoteKind | None = _KIND_FILTER
) -> list[dict[str, Any]]:
    content = port.get_context(actor, project_id).content
    kinds = [kind] if kind else list(_KIND_TO_SECTION)
    items: list[dict[str, Any]] = []
    for one_kind in kinds:
        section = _KIND_TO_SECTION[one_kind]
        items.extend(
            {**item.model_dump(mode="json"), "kind": one_kind} for item in content.section(section)
        )
    return items


@router.post("", status_code=201)
def create_note(
    project_id: str, body: NoteCreateRequest, actor: ActorDep, port: PortDep
) -> CommitResult:
    section = _KIND_TO_SECTION[body.kind]
    op = AddItem(section=section, fields=body.fields)
    return port.commit_context(
        actor, project_id, base_version=body.base_version, ops=[op], message=body.message
    )


@router.post("/{note_id}/archive")
def archive_note(
    project_id: str, note_id: str, body: EntityArchiveRequest, actor: ActorDep, port: PortDep
) -> CommitResult:
    section = _PREFIX_TO_SECTION.get(note_id.split("_", 1)[0])
    if section is None:
        raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, f"{note_id!r} is not a note id.")
    op = ArchiveItem(section=section, id=note_id, reason=body.reason)
    return port.commit_context(
        actor, project_id, base_version=body.base_version, ops=[op], message=body.message
    )
