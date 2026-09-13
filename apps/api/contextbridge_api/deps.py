"""FastAPI dependencies: the port, request context, and the authenticated actor."""

from typing import Annotated

from fastapi import Depends, Request

from contextbridge_api.errors import request_id_of
from contextbridge_api.headers import SESSION_COOKIE
from contextbridge_api.settings import ApiSettings
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.schema.auth import Actor, RequestContext


def get_port(request: Request) -> ContextBridgePort:
    port: ContextBridgePort = request.app.state.port
    return port


def get_api_settings(request: Request) -> ApiSettings:
    settings: ApiSettings = request.app.state.api_settings
    return settings


def get_request_context(request: Request) -> RequestContext:
    user_agent = request.headers.get("user-agent")
    return RequestContext(
        request_id=request_id_of(request),
        client_ip=request.client.host if request.client else None,
        user_agent=user_agent[:200] if user_agent else None,
    )


def get_actor(request: Request, port: Annotated[ContextBridgePort, Depends(get_port)]) -> Actor:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")
    return port.authenticate_session(token)


PortDep = Annotated[ContextBridgePort, Depends(get_port)]
SettingsDep = Annotated[ApiSettings, Depends(get_api_settings)]
ContextDep = Annotated[RequestContext, Depends(get_request_context)]
ActorDep = Annotated[Actor, Depends(get_actor)]
