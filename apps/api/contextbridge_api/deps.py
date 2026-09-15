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
    """The browser (local and cloud web UI) authenticates with the ``cb_session`` cookie. A
    non-browser caller — ``RemoteContextBridge`` (PLAN §19 Phase 19: the CLI and MCP server in
    cloud mode) — has no cookie jar and authenticates with a bearer API token instead, the same
    token ``authenticate_token`` already validates for every other caller of that method. The
    cookie is checked first since it is the overwhelmingly common case (every browser request);
    a request carrying neither is unauthenticated, and one carrying both trusts the cookie, since
    only a same-origin browser page can ever attach it.
    """
    session_token = request.cookies.get(SESSION_COOKIE)
    if session_token:
        return port.authenticate_session(session_token)
    authorization = request.headers.get("authorization", "")
    scheme, _, bearer_token = authorization.partition(" ")
    if scheme.lower() == "bearer" and bearer_token:
        return port.authenticate_token(bearer_token)
    raise ContextBridgeError(ErrorCode.UNAUTHENTICATED, "Sign in to continue.")


PortDep = Annotated[ContextBridgePort, Depends(get_port)]
SettingsDep = Annotated[ApiSettings, Depends(get_api_settings)]
ContextDep = Annotated[RequestContext, Depends(get_request_context)]
ActorDep = Annotated[Actor, Depends(get_actor)]
