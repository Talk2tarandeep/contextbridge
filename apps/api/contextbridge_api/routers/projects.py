"""Project routes (PLAN §14.1). Rename and archive arrive when the dashboard needs them; Phase 5
added create and fetch, Phase 9 (the dashboard) adds list, Phase 13 adds the one MCP policy a
project owner can toggle, and Phase 16 adds delete and the owner-only audit log."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.audit import AuditEntry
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


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, actor: ActorDep, port: PortDep) -> None:
    port.delete_project(actor, project_id)


@router.get("/{project_id}/audit")
def get_audit_log(project_id: str, actor: ActorDep, port: PortDep) -> list[AuditEntry]:
    return port.list_audit_log(actor, project_id)
