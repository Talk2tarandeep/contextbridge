"""Context engine routes (PLAN §10.2, §10.3-10.5, §14.1)."""

from fastapi import APIRouter, Query

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.diff import ChangesSince, ContextDiff
from contextbridge_core.schema.live import ProjectContext, QualityReport
from contextbridge_core.schema.ops import CommitOpsRequest, CommitResult
from contextbridge_core.schema.snapshot import ContextSnapshot, VersionMeta

router = APIRouter(prefix="/projects/{project_id}", tags=["context"])


@router.get("/context")
def get_context(project_id: str, actor: ActorDep, port: PortDep) -> ProjectContext:
    return port.get_context(actor, project_id)


@router.get("/quality")
def get_quality(project_id: str, actor: ActorDep, port: PortDep) -> QualityReport:
    return port.get_quality(actor, project_id)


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


@router.get("/versions/{number}")
def get_version(project_id: str, number: int, actor: ActorDep, port: PortDep) -> ContextSnapshot:
    return port.get_version(actor, project_id, number)


@router.get("/diff")
def diff_versions(
    project_id: str,
    actor: ActorDep,
    port: PortDep,
    from_: int = Query(..., alias="from", ge=1),
    to: int = Query(..., ge=1),
) -> ContextDiff:
    return port.diff_versions(actor, project_id, from_, to)


@router.post("/versions/{number}/restore")
def restore(project_id: str, number: int, actor: ActorDep, port: PortDep) -> CommitResult:
    return port.restore(actor, project_id, number)


@router.get("/changes")
def changes_since(
    project_id: str, actor: ActorDep, port: PortDep, since: int = Query(..., ge=1)
) -> ChangesSince:
    return port.changes_since(actor, project_id, since)
