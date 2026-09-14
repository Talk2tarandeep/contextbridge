"""Job polling (PLAN §4.7, §14.1). Not nested under a project: the project is discovered from the
job row itself, and read authorization is checked against that project.
"""

from fastapi import APIRouter

from contextbridge_api.deps import ActorDep, PortDep
from contextbridge_core.schema.imports import JobView

router = APIRouter(tags=["jobs"])


@router.get("/jobs/{job_id}")
def get_job(job_id: str, actor: ActorDep, port: PortDep) -> JobView:
    return port.get_job(actor, job_id)
