"""``ConnectionHub``: the WebSocket connection registry (PLAN §19 Phase 17).

One process, one hub (ADR-001: local mode is a modular monolith) — a plain ``dict`` of
``project_id -> set[WebSocket]``, mutated only from the asyncio event loop that owns the sockets
(the WS route handler is the only caller of ``subscribe``/``unsubscribe``/``unsubscribe_all``, and
all three are synchronous dict operations with no ``await`` in between, so there is no race to
guard against there).

``publish`` is the one method every core service actually calls (it satisfies
``contextbridge_core.services.interfaces.EventPublisher`` structurally), and it is the one place
threading actually matters: service code runs on FastAPI's threadpool (every route handler in this
codebase is a sync ``def``, and import jobs run via ``BackgroundTasks``), never on the event loop
itself, so crossing back onto the loop to actually send a WebSocket frame needs
``asyncio.run_coroutine_threadsafe`` — a plain ``await`` from a worker thread would raise.
"""

import asyncio
from typing import Any

from starlette.websockets import WebSocket


class ConnectionHub:
    def __init__(self) -> None:
        self._subscriptions: dict[str, set[WebSocket]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Called once, from the app's lifespan startup, so ``publish`` (called from any thread)
        knows which running loop actually owns the sockets."""
        self._loop = loop

    def subscribe(self, project_id: str, websocket: WebSocket) -> None:
        self._subscriptions.setdefault(project_id, set()).add(websocket)

    def unsubscribe(self, project_id: str, websocket: WebSocket) -> None:
        sockets = self._subscriptions.get(project_id)
        if sockets is None:
            return
        sockets.discard(websocket)
        if not sockets:
            del self._subscriptions[project_id]

    def unsubscribe_all(self, websocket: WebSocket) -> None:
        for project_id in list(self._subscriptions):
            self.unsubscribe(project_id, websocket)

    async def _broadcast(self, project_id: str, event: str, data: dict[str, Any]) -> None:
        message = {"type": event, "project_id": project_id, "data": data}
        for websocket in list(self._subscriptions.get(project_id, ())):
            try:
                await websocket.send_json(message)
            except Exception:
                # The socket is dead; the client's own receive loop will see the disconnect and
                # clean up via unsubscribe_all. Dropping the send here just avoids one broadcast
                # failing every *other* subscriber because one socket went away mid-loop.
                self.unsubscribe(project_id, websocket)

    def publish(self, *, project_id: str, event: str, data: dict[str, Any]) -> None:
        """The core's ``EventPublisher`` Protocol. A no-op until ``bind_loop`` has run (there is a
        brief window at process startup, and every unit test that builds a bridge without going
        through ``create_app``'s lifespan, where nothing is listening yet anyway)."""
        if self._loop is None:
            return
        asyncio.run_coroutine_threadsafe(self._broadcast(project_id, event, data), self._loop)
