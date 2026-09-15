"""Git verification routes (PLAN §11, §14.1, §19 Phase 19).

Local mode syncs by having the server run `git` itself (``POST .../git/sync``). Cloud mode instead
has the CLI run `git` on the developer's own machine and upload the facts (``POST
.../git/snapshots``) — the server never runs `git` and never reads ``repo_path`` for this path.
"""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.live import GitSnapshotUpload, GitStateSummary

router = APIRouter(prefix="/projects/{project_id}/git", tags=["git"])


@router.get("")
def get_git_state(project_id: str, actor: ActorDep, port: PortDep) -> GitStateSummary | None:
    return port.get_git_state(actor, project_id)


@router.post("/sync")
def sync_git(project_id: str, actor: ActorDep, port: PortDep) -> GitStateSummary:
    return port.sync_git(actor, project_id)


@router.post("/snapshots")
def upload_git_snapshot(
    project_id: str, body: GitSnapshotUpload, actor: ActorDep, port: PortDep
) -> GitStateSummary:
    return port.record_git_snapshot(actor, project_id, body)
