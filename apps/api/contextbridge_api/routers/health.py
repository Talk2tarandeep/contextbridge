from fastapi import APIRouter

from contextbridge_api.deps import PortDep
from contextbridge_core.schema.auth import HealthStatus

router = APIRouter(tags=["health"])


@router.get("/health")
def health(port: PortDep) -> HealthStatus:
    return port.health()
