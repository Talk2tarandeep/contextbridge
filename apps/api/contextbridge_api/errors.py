"""The HTTP error envelope (PLAN §14.2) and exception handlers.

Every error response looks like:
    {"error": {"code": "...", "message": "...", "details": {...}, "request_id": "req_..."}}
Status codes come from the core's ERROR_SPECS table. Unexpected exceptions never leak details:
the client gets a reference id, the server log gets the (redacted) traceback.
"""

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from contextbridge_api.headers import REQUEST_ID_HEADER, SECURITY_HEADERS
from contextbridge_core.errors import ERROR_SPECS, ContextBridgeError, ErrorCode

log = structlog.get_logger("contextbridge.api")

_STATUS_TO_CODE: dict[int, ErrorCode] = {
    400: ErrorCode.VALIDATION_ERROR,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.PERMISSION_DENIED,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    429: ErrorCode.RATE_LIMITED,
}


def request_id_of(scope_or_request: Request | dict[str, Any]) -> str:
    scope = scope_or_request.scope if isinstance(scope_or_request, Request) else scope_or_request
    state = scope.get("state") or {}
    return str(state.get("request_id", "req_unknown"))


def error_response(
    code: ErrorCode,
    message: str,
    request_id: str,
    *,
    details: dict[str, Any] | None = None,
    retry_after_seconds: int | None = None,
) -> JSONResponse:
    # Set here as well as in RequestContextMiddleware: the catch-all 500 handler runs outside
    # our middleware (in Starlette's ServerErrorMiddleware), so it must add them itself.
    headers = {REQUEST_ID_HEADER: request_id, **dict(SECURITY_HEADERS)}
    if retry_after_seconds:
        headers["Retry-After"] = str(retry_after_seconds)
    body = {
        "error": {
            "code": code.value,
            "message": message,
            "details": details or {},
            "request_id": request_id,
        }
    }
    return JSONResponse(body, status_code=ERROR_SPECS[code].http_status, headers=headers)


async def _contextbridge_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ContextBridgeError)
    return error_response(
        exc.code,
        exc.message,
        request_id_of(request),
        details=exc.details,
        retry_after_seconds=exc.retry_after_seconds,
    )


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Report locations and messages only: never echo submitted values (they may be secrets).
    problems = [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors()
    ]
    return error_response(
        ErrorCode.VALIDATION_ERROR,
        "The request is not valid.",
        request_id_of(request),
        details={"problems": problems},
    )


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    fallback = ErrorCode.INTERNAL_ERROR if exc.status_code >= 500 else ErrorCode.VALIDATION_ERROR
    code = _STATUS_TO_CODE.get(exc.status_code, fallback)
    message = {
        ErrorCode.NOT_FOUND: "Not found.",
        ErrorCode.METHOD_NOT_ALLOWED: "This method is not allowed on this path.",
    }.get(code, str(exc.detail))
    return error_response(code, message, request_id_of(request))


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = request_id_of(request)
    log.exception("http.unhandled_error", path=request.url.path, request_id=request_id)
    return error_response(
        ErrorCode.INTERNAL_ERROR,
        f"Something went wrong on our side. Reference: {request_id}",
        request_id,
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ContextBridgeError, _contextbridge_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled_error)
