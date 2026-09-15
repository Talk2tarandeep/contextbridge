"""Imports and proposals (PLAN §9, §14.1). Extraction runs as a background task (PLAN §4.7): the
request returns as soon as the ``imports``/``jobs`` rows exist, and the client polls
``GET /jobs/{id}``.
"""

from fastapi import APIRouter, BackgroundTasks

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.imports import (
    ApplyProposalRequest,
    ApplyResult,
    ImportCreateRequest,
    ImportStartResult,
    ImportView,
    PackageImportRequest,
    ProposalView,
    RejectProposalRequest,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["imports"])


@router.post("/imports", status_code=201)
def start_import(
    project_id: str,
    body: ImportCreateRequest,
    actor: ActorDep,
    port: PortDep,
    background_tasks: BackgroundTasks,
) -> ImportStartResult:
    result = port.start_import(actor, project_id, body)
    # The raw text is never persisted unredacted; it flows straight from the request into the
    # background task and is discarded once the pipeline has cleaned and redacted it.
    background_tasks.add_task(port.run_import_job, result.import_id, result.job_id, body.raw_text)
    return result


@router.post("/imports/package", status_code=201)
def import_package(
    project_id: str, body: PackageImportRequest, actor: ActorDep, port: PortDep
) -> ProposalView:
    """Restore/migrate from a ``.contextbridge.json`` export (PLAN §7.7). Synchronous, unlike
    ``start_import``: there's no provider call to wait on, only the same candidate scan and merge
    classification an ordinary import runs - a proposal, not a direct write."""
    return port.import_package(actor, project_id, body.raw_package)


@router.get("/imports")
def list_imports(project_id: str, actor: ActorDep, port: PortDep) -> list[ImportView]:
    return port.list_imports(actor, project_id)


@router.get("/imports/{import_id}")
def get_import(project_id: str, import_id: str, actor: ActorDep, port: PortDep) -> ImportView:
    return port.get_import(actor, project_id, import_id)


@router.get("/proposals/{proposal_id}")
def get_proposal(project_id: str, proposal_id: str, actor: ActorDep, port: PortDep) -> ProposalView:
    return port.get_proposal(actor, project_id, proposal_id)


@router.post("/proposals/{proposal_id}/apply")
def apply_proposal(
    project_id: str, proposal_id: str, body: ApplyProposalRequest, actor: ActorDep, port: PortDep
) -> ApplyResult:
    return port.apply_proposal(actor, project_id, proposal_id, body)


@router.post("/proposals/{proposal_id}/reject", status_code=204)
def reject_proposal(
    project_id: str, proposal_id: str, body: RejectProposalRequest, actor: ActorDep, port: PortDep
) -> None:
    port.reject_proposal(actor, project_id, proposal_id, body)
