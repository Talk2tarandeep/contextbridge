"""Agent session routes (PLAN §14.1). Sessions are live state: creating or renaming one does not
create a new context version, so these do not go through ``/context/ops``."""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.live import SessionSummary
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest

router = APIRouter(prefix="/projects/{project_id}/sessions", tags=["sessions"])


@router.get("")
def list_sessions(project_id: str, actor: ActorDep, port: PortDep) -> list[SessionSummary]:
    return port.list_sessions(actor, project_id)


@router.post("", status_code=201)
def create_session(
    project_id: str, body: SessionCreateRequest, actor: ActorDep, port: PortDep
) -> SessionSummary:
    return port.create_session(actor, project_id, body)


@router.patch("/{session_id}")
def update_session(
    project_id: str, session_id: str, body: SessionUpdateRequest, actor: ActorDep, port: PortDep
) -> SessionSummary:
    return port.update_session(actor, project_id, session_id, body)
