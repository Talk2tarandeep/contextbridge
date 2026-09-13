"""Project routes (PLAN §14.1). Full CRUD (list, rename, archive, delete) arrives when the
dashboard needs it; Phase 5 only needs create and fetch."""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", status_code=201)
def create_project(body: ProjectCreateRequest, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.create_project(actor, body)


@router.get("/{project_id}")
def get_project(project_id: str, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.get_project(actor, project_id)
