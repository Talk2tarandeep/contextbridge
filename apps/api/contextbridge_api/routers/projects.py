"""Project routes (PLAN §14.1). Rename, archive and delete arrive when the dashboard needs them;
Phase 5 added create and fetch, Phase 9 (the dashboard) adds list, Phase 13 adds the one MCP
policy setting a project owner can toggle."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.project import ProjectCreateRequest, ProjectSummary

router = APIRouter(prefix="/projects", tags=["projects"])


class McpAutoApplyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("")
def list_projects(actor: ActorDep, port: PortDep) -> list[ProjectSummary]:
    return port.list_projects(actor)


@router.post("", status_code=201)
def create_project(body: ProjectCreateRequest, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.create_project(actor, body)


@router.get("/{project_id}")
def get_project(project_id: str, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.get_project(actor, project_id)


@router.patch("/{project_id}/mcp-auto-apply")
def set_mcp_auto_apply(
    project_id: str, body: McpAutoApplyUpdate, actor: ActorDep, port: PortDep
) -> ProjectSummary:
    return port.set_mcp_auto_apply(actor, project_id, body.enabled)
