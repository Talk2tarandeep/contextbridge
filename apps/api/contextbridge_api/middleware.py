"""Security middleware (PLAN §18.8, threat T8). Pure ASGI, listed outermost first in main.py:

1. RequestContextMiddleware  request id, security headers, access log (path only, never query)
2. HostCheckMiddleware       rejects unexpected Host headers (DNS-rebinding protection)
3. BodySizeLimitMiddleware   413 before large bodies are read (2 MB imports, 256 KB elsewhere)
4. CORSMiddleware            (Starlette) strict origin allowlist
5. OriginCheckMiddleware     blocks cross-site state-changing requests (CSRF protection)
"""

import re
import secrets
import time
from collections.abc import MutableMapping
from typing import Any, Final

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from contextbridge_api.errors import error_response, request_id_of
from contextbridge_api.headers import (
    CONTENT_SECURITY_POLICY,
    DOCS_PATH,
    REQUEST_ID_HEADER,
    SECURITY_HEADERS,
    SESSION_COOKIE,
)
from contextbridge_core.errors import ErrorCode

log = structlog.get_logger("contextbridge.api")

SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
_IMPORT_PATH: Final = re.compile(r"^/api/v1/projects/[^/]+/imports/?$")


async def _reject(scope: Scope, send: Send, code: ErrorCode, message: str) -> None:
    """Send an error envelope directly, without calling the application."""
    response = error_response(code, message, request_id_of(dict(scope)))

    async def no_body() -> Message:
        return {"type": "http.disconnect"}

    await response(scope, no_body, send)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = f"req_{secrets.token_urlsafe(12)}"
        state: MutableMapping[str, Any] = scope.setdefault("state", {})
        state["request_id"] = request_id
        path: str = scope["path"]
        status = {"code": 500}
        started = time.perf_counter()

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                for name, value in SECURITY_HEADERS:
                    if name not in headers:
                        headers[name] = value
                if path != DOCS_PATH and "Content-Security-Policy" not in headers:
                    headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
                if path.startswith("/api/v1/auth"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_with_headers)
            finally:
                log.info(
                    "http.request",
                    method=scope["method"],
                    path=path,  # never the query string: it can carry one-time codes
                    status=status["code"],
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )


def hostname(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):  # IPv6 literal, e.g. [::1]:8787
        return host[: host.find("]") + 1] if "]" in host else host
    return host.split(":", 1)[0]


class HostCheckMiddleware:
    def __init__(self, app: ASGIApp, allowed_hosts: list[str]) -> None:
        self.app = app
        self.allowed = frozenset(host.lower() for host in allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            host = Headers(scope=scope).get("host")
            if not host or hostname(host) not in self.allowed:
                await _reject(scope, send, ErrorCode.HOST_NOT_ALLOWED, "Host not allowed.")
                return
        await self.app(scope, receive, send)


class BodySizeLimitMiddleware:
    """Rejects declared oversize bodies before reading them, and streamed (chunked) bodies as soon
    as they cross the limit. In the streamed case the 413 is sent here and the application sees a
    client disconnect: FastAPI would otherwise turn a read error into a 422.
    """

    def __init__(self, app: ASGIApp, *, default_limit: int, import_limit: int) -> None:
        self.app = app
        self.default_limit = default_limit
        self.import_limit = import_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_import = bool(_IMPORT_PATH.match(scope["path"]))
        limit = self.import_limit if is_import else self.default_limit
        code = ErrorCode.IMPORT_TOO_LARGE if is_import else ErrorCode.PAYLOAD_TOO_LARGE
        message = f"The request body is larger than the limit of {limit:,} bytes."

        declared = Headers(scope=scope).get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await _reject(scope, send, code, message)
            return

        received = 0
        response_started = False
        rejected = False

        async def limited_receive() -> Message:
            nonlocal received, rejected, response_started
            if rejected:
                return {"type": "http.disconnect"}
            message_in = await receive()
            if message_in["type"] == "http.request":
                received += len(message_in.get("body", b""))
                if received > limit:
                    rejected = True
                    if not response_started:
                        response_started = True
                        await _reject(scope, send, code, message)
                    return {"type": "http.disconnect"}
            return message_in

        async def tracking_send(message_out: Message) -> None:
            nonlocal response_started
            if rejected:
                return  # the 413 has been sent; discard whatever the application produces
            if message_out["type"] == "http.response.start":
                response_started = True
            await send(message_out)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except Exception:
            if not rejected:
                raise
            # The client already has its 413; the app's reaction to the disconnect is irrelevant.


class OriginCheckMiddleware:
    """Browsers always send Origin on cross-site POST/PUT/PATCH/DELETE. A state-changing request
    that carries the session cookie must come from an allowed origin.
    """

    def __init__(self, app: ASGIApp, allowed_origins: frozenset[str]) -> None:
        self.app = app
        self.allowed = allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            has_session = f"{SESSION_COOKIE}=" in headers.get("cookie", "")
            if origin is not None and origin.rstrip("/") not in self.allowed:
                await _reject(
                    scope, send, ErrorCode.ORIGIN_NOT_ALLOWED, "Cross-site request blocked."
                )
                return
            if origin is None and has_session:
                await _reject(
                    scope,
                    send,
                    ErrorCode.ORIGIN_NOT_ALLOWED,
                    "Cross-site request blocked: the Origin header is missing.",
                )
                return
        await self.app(scope, receive, send)
