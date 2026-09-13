"""Context engine routes (PLAN §10.2, §14.1)."""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.live import ProjectContext
from contextbridge_core.schema.ops import CommitOpsRequest, CommitResult
from contextbridge_core.schema.snapshot import VersionMeta

router = APIRouter(prefix="/projects/{project_id}", tags=["context"])


@router.get("/context")
def get_context(project_id: str, actor: ActorDep, port: PortDep) -> ProjectContext:
    return port.get_context(actor, project_id)


@router.post("/context/ops")
def commit_ops(
    project_id: str, body: CommitOpsRequest, actor: ActorDep, port: PortDep
) -> CommitResult:
    return port.commit_context(
        actor, project_id, base_version=body.base_version, ops=body.ops, message=body.message
    )


@router.get("/versions")
def list_versions(project_id: str, actor: ActorDep, port: PortDep) -> list[VersionMeta]:
    return port.list_versions(actor, project_id)
