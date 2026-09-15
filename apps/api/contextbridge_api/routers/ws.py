"""``WS /ws`` (PLAN §14.1, §19 Phase 17): authenticated with the session cookie, origin- and
host-checked exactly like every mutating HTTP route, then per-project channels with a membership
check on every subscribe.

None of ``HostCheckMiddleware``/``OriginCheckMiddleware``/``RequestContextMiddleware`` apply to a
WebSocket handshake (they all gate on ``scope["type"] == "http"``, and Starlette's
``CORSMiddleware`` does the same) — so this handler repeats those checks itself, by hand, before
accepting the socket.
"""

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from contextbridge_api.headers import SESSION_COOKIE
from contextbridge_api.middleware import hostname
from contextbridge_api.settings import ApiSettings
from contextbridge_api.ws import ConnectionHub
from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.schema.auth import Actor

router = APIRouter()
log = structlog.get_logger("contextbridge.ws")

POLICY_VIOLATION = 1008


async def _reject(websocket: WebSocket, reason: str) -> None:
    log.info("ws.rejected", reason=reason)
    await websocket.close(code=POLICY_VIOLATION)


async def _authenticate(websocket: WebSocket, port: ContextBridgePort) -> Actor | None:
    token = websocket.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    try:
        actor: Actor = await run_in_threadpool(port.authenticate_session, token)
    except ContextBridgeError:
        return None
    return actor


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    settings: ApiSettings = websocket.app.state.api_settings
    port: ContextBridgePort = websocket.app.state.port

    host = websocket.headers.get("host")
    if not host or hostname(host) not in {h.lower() for h in settings.allowed_hosts}:
        await _reject(websocket, "host_not_allowed")
        return
    origin = websocket.headers.get("origin")
    if not origin or origin.rstrip("/") not in settings.allowed_origins:
        await _reject(websocket, "origin_not_allowed")
        return
    actor = await _authenticate(websocket, port)
    if actor is None:
        await _reject(websocket, "unauthenticated")
        return

    await websocket.accept()
    hub: ConnectionHub = websocket.app.state.ws_hub
    try:
        while True:
            message = await websocket.receive_json()
            action = message.get("action") if isinstance(message, dict) else None
            project_id = message.get("project_id") if isinstance(message, dict) else None
            if not isinstance(project_id, str) or action not in ("subscribe", "unsubscribe"):
                await websocket.send_json({"type": "error", "message": "Malformed message."})
                continue

            if action == "unsubscribe":
                hub.unsubscribe(project_id, websocket)
                await websocket.send_json({"type": "unsubscribed", "project_id": project_id})
                continue

            # PLAN §19 Phase 17 acceptance (3): the exact READ-floor authorization check every
            # other project-scoped GET route makes — `get_project` raises NOT_FOUND (a hidden or
            # nonexistent project look identical, S3) if the actor has no role here.
            try:
                await run_in_threadpool(port.get_project, actor, project_id)
            except ContextBridgeError as exc:
                await websocket.send_json(
                    {"type": "error", "project_id": project_id, "message": exc.message}
                )
                continue
            hub.subscribe(project_id, websocket)
            await websocket.send_json({"type": "subscribed", "project_id": project_id})
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe_all(websocket)
