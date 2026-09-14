"""Git verification routes (PLAN §11, §14.1). Local mode only — the server runs git itself; the
CLI-upload path for cloud mode (``POST /git/snapshots``) is Final Polish.
"""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.live import GitStateSummary

router = APIRouter(prefix="/projects/{project_id}/git", tags=["git"])


@router.get("")
def get_git_state(project_id: str, actor: ActorDep, port: PortDep) -> GitStateSummary | None:
    return port.get_git_state(actor, project_id)


@router.post("/sync")
def sync_git(project_id: str, actor: ActorDep, port: PortDep) -> GitStateSummary:
    return port.sync_git(actor, project_id)
