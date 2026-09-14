"""Conflict routes (PLAN §9.9, §14.1)."""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.conflicts import ConflictView, ResolveConflictRequest

router = APIRouter(prefix="/projects/{project_id}/conflicts", tags=["conflicts"])


@router.get("")
def list_conflicts(
    project_id: str, actor: ActorDep, port: PortDep, status: str | None = None
) -> list[ConflictView]:
    return port.list_conflicts(actor, project_id, status)


@router.post("/{conflict_id}/resolve")
def resolve_conflict(
    project_id: str, conflict_id: str, body: ResolveConflictRequest, actor: ActorDep, port: PortDep
) -> ConflictView:
    return port.resolve_conflict(actor, project_id, conflict_id, body)
