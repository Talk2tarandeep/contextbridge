"""FastAPI application factory."""

from fastapi import FastAPI
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware

from contextbridge_api import __version__
from contextbridge_api.errors import install_error_handlers
from contextbridge_api.middleware import (
    BodySizeLimitMiddleware,
    HostCheckMiddleware,
    OriginCheckMiddleware,
    RequestContextMiddleware,
)
from contextbridge_api.routers import (
    auth,
    conflicts,
    context,
    entities,
    git,
    handoffs,
    health,
    imports,
    jobs,
    notes,
    projects,
    sessions,
)
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.settings import CoreSettings

API_PREFIX = "/api/v1"


def build_middleware(settings: ApiSettings) -> list[Middleware]:
    """Outermost first. See middleware.py for what each layer protects against."""
    return [
        Middleware(RequestContextMiddleware),
        Middleware(HostCheckMiddleware, allowed_hosts=settings.allowed_hosts),
        Middleware(
            BodySizeLimitMiddleware,
            default_limit=settings.max_body_bytes,
            import_limit=settings.max_import_body_bytes,
        ),
        Middleware(
            CORSMiddleware,
            allow_origins=sorted(settings.allowed_origins),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
            allow_headers=["Content-Type", "If-Match"],
            expose_headers=["X-Request-ID", "Retry-After"],
        ),
        Middleware(OriginCheckMiddleware, allowed_origins=settings.allowed_origins),
    ]


def create_app(
    *,
    core_settings: CoreSettings | None = None,
    api_settings: ApiSettings | None = None,
    port: ContextBridgePort | None = None,
) -> FastAPI:
    api_settings = api_settings or ApiSettings()
    bridge = port or LocalContextBridge(core_settings or CoreSettings())

    app = FastAPI(
        title="ContextBridge API",
        version=__version__,
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
        middleware=build_middleware(api_settings),
    )
    app.state.port = bridge
    app.state.api_settings = api_settings
    install_error_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(auth.router, prefix=API_PREFIX)
    app.include_router(projects.router, prefix=API_PREFIX)
    app.include_router(context.router, prefix=API_PREFIX)
    app.include_router(sessions.router, prefix=API_PREFIX)
    app.include_router(notes.router, prefix=API_PREFIX)
    for entity_router in entities.routers:
        app.include_router(entity_router, prefix=API_PREFIX)
    app.include_router(imports.router, prefix=API_PREFIX)
    app.include_router(jobs.router, prefix=API_PREFIX)
    app.include_router(handoffs.router, prefix=API_PREFIX)
    app.include_router(git.router, prefix=API_PREFIX)
    app.include_router(conflicts.router, prefix=API_PREFIX)
    return app
