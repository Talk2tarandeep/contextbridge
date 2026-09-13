"""Entity shortcut routes (PLAN §14.1): thin wrappers that build ``ContextOp``s and go through the
same ``commit_context`` as ``POST /context/ops``. Editing an item's fields uses that general
endpoint directly (``UpdateItemFields``); these shortcuts cover the common list/create/archive
cases with a plain path instead of the ``{section, ...}`` op shape.

One router per section, built by ``_entity_router`` so the six sections that map 1:1 onto a table
(tasks, decisions, failed_attempts, bugs, tech_stack, important_files) don't repeat the same three
routes six times. ``requirements``/``constraints``/``current_state``/``next_actions``/
``preferences`` share one table (``context_notes``) and are exposed together as ``/notes``
(``routers/notes.py``), so they are not part of this factory.
"""

from typing import Any, Final

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.ops import (
    AddItem,
    ArchiveItem,
    CommitResult,
    EntityArchiveRequest,
    EntityCreateRequest,
)
from contextbridge_core.schema.primitives import SectionName


def _entity_router(*, path: str, section: SectionName, tag: str) -> APIRouter:
    router = APIRouter(prefix=f"/projects/{{project_id}}/{path}", tags=[tag])

    @router.get("")
    def list_items(project_id: str, actor: ActorDep, port: PortDep) -> list[dict[str, Any]]:
        content = port.get_context(actor, project_id).content
        return [item.model_dump(mode="json") for item in content.section(section)]

    @router.post("", status_code=201)
    def create_item(
        project_id: str, body: EntityCreateRequest, actor: ActorDep, port: PortDep
    ) -> CommitResult:
        op = AddItem(section=section, fields=body.fields)
        return port.commit_context(
            actor, project_id, base_version=body.base_version, ops=[op], message=body.message
        )

    @router.post("/{item_id}/archive")
    def archive_item(
        project_id: str, item_id: str, body: EntityArchiveRequest, actor: ActorDep, port: PortDep
    ) -> CommitResult:
        op = ArchiveItem(section=section, id=item_id, reason=body.reason)
        return port.commit_context(
            actor, project_id, base_version=body.base_version, ops=[op], message=body.message
        )

    return router


# path segment -> (ContextContent section, OpenAPI tag), per PLAN §14.1's entity shortcut list.
_SECTIONS: Final[list[tuple[str, SectionName, str]]] = [
    ("tasks", "tasks", "tasks"),
    ("decisions", "decisions", "decisions"),
    ("failures", "failed_attempts", "failures"),
    ("bugs", "bugs", "bugs"),
    ("tech", "tech_stack", "tech-stack"),
    ("files", "important_files", "files"),
]

routers: Final[list[APIRouter]] = [
    _entity_router(path=path, section=section, tag=tag) for path, section, tag in _SECTIONS
]
