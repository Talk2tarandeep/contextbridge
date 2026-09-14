"""Project routes (PLAN §14.1). Rename, archive and delete arrive when the dashboard needs them;
Phase 5 added create and fetch, Phase 9 (the dashboard) adds list."""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("")
def list_projects(actor: ActorDep, port: PortDep) -> list[ProjectSummary]:
    return port.list_projects(actor)


@router.post("", status_code=201)
def create_project(body: ProjectCreateRequest, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.create_project(actor, body)


@router.get("/{project_id}")
def get_project(project_id: str, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.get_project(actor, project_id)
