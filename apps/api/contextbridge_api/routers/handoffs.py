"""Handoffs and the plain export (PLAN §12, §14.1)."""

from typing import Literal

from fastapi import APIRouter, Query, Response

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.handoff import (
    HandoffCreateRequest,
    HandoffDetail,
    HandoffSummary,
    HandoffValidateRequest,
    ValidationResult,
)
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.project import ProjectSummary

router = APIRouter(prefix="/projects/{project_id}", tags=["handoffs"])


@router.post("/handoffs/validate")
def validate_handoff(
    project_id: str, body: HandoffValidateRequest, actor: ActorDep, port: PortDep
) -> ValidationResult:
    return port.validate_handoff(actor, project_id, body)


@router.post("/handoffs", status_code=201)
def create_handoff(
    project_id: str, body: HandoffCreateRequest, actor: ActorDep, port: PortDep
) -> HandoffDetail:
    return port.create_handoff(actor, project_id, body)


@router.get("/handoffs")
def list_handoffs(project_id: str, actor: ActorDep, port: PortDep) -> list[HandoffSummary]:
    return port.list_handoffs(actor, project_id)


@router.get("/handoffs/{handoff_id}")
def get_handoff(project_id: str, handoff_id: str, actor: ActorDep, port: PortDep) -> HandoffDetail:
    return port.get_handoff(actor, project_id, handoff_id)


@router.get("/handoffs/{handoff_id}/download")
def download_handoff(
    project_id: str,
    handoff_id: str,
    actor: ActorDep,
    port: PortDep,
    format: Literal["json", "markdown"] = Query(...),
) -> Response:
    content, media_type = port.download_handoff(actor, project_id, handoff_id, format)
    extension = "json" if format == "json" else "md"
    headers = {"Content-Disposition": f'attachment; filename="handoff.{extension}"'}
    return Response(content=content, media_type=media_type, headers=headers)


@router.post("/handoffs/{handoff_id}/publish")
def publish_handoff(
    project_id: str, handoff_id: str, actor: ActorDep, port: PortDep
) -> ProjectSummary:
    return port.publish_handoff(actor, project_id, handoff_id)


@router.delete("/handoffs/publish")
def unpublish_handoff(project_id: str, actor: ActorDep, port: PortDep) -> ProjectSummary:
    return port.unpublish_handoff(actor, project_id)


@router.get("/export")
def export_project(project_id: str, actor: ActorDep, port: PortDep) -> ContextPackage:
    return port.export(actor, project_id)
