"""Errors shared by every adapter (PLAN §14.2).

The core raises ``ContextBridgeError``. Adapters look the code up in ``ERROR_SPECS`` to choose an
HTTP status or CLI exit code; they never invent their own codes or messages.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    NOT_FOUND = "NOT_FOUND"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    ORIGIN_NOT_ALLOWED = "ORIGIN_NOT_ALLOWED"
    HOST_NOT_ALLOWED = "HOST_NOT_ALLOWED"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    PROPOSAL_STALE = "PROPOSAL_STALE"
    NO_CHANGES = "NO_CHANGES"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    IMPORT_TOO_LARGE = "IMPORT_TOO_LARGE"
    RATE_LIMITED = "RATE_LIMITED"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    REPO_NOT_FOUND = "REPO_NOT_FOUND"
    NOT_A_GIT_REPO = "NOT_A_GIT_REPO"
    GIT_NOT_INSTALLED = "GIT_NOT_INSTALLED"
    GIT_TIMEOUT = "GIT_TIMEOUT"
    GIT_ERROR = "GIT_ERROR"
    LLM_NOT_CONFIGURED = "LLM_NOT_CONFIGURED"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_OUTPUT_INVALID = "LLM_OUTPUT_INVALID"
    HANDOFF_BUDGET_TOO_SMALL = "HANDOFF_BUDGET_TOO_SMALL"
    JOB_INTERRUPTED = "JOB_INTERRUPTED"
    DATABASE_NOT_READY = "DATABASE_NOT_READY"
    INTERNAL_ERROR = "INTERNAL_ERROR"


@dataclass(frozen=True)
class ErrorSpec:
    http_status: int
    cli_exit: int


ERROR_SPECS: Final[dict[ErrorCode, ErrorSpec]] = {
    ErrorCode.VALIDATION_ERROR: ErrorSpec(422, 1),
    ErrorCode.UNAUTHENTICATED: ErrorSpec(401, 4),
    ErrorCode.NOT_FOUND: ErrorSpec(404, 1),
    ErrorCode.PERMISSION_DENIED: ErrorSpec(403, 4),
    ErrorCode.ORIGIN_NOT_ALLOWED: ErrorSpec(403, 4),
    ErrorCode.HOST_NOT_ALLOWED: ErrorSpec(400, 1),
    ErrorCode.METHOD_NOT_ALLOWED: ErrorSpec(405, 1),
    ErrorCode.VERSION_CONFLICT: ErrorSpec(409, 5),
    ErrorCode.PROPOSAL_STALE: ErrorSpec(409, 5),
    ErrorCode.NO_CHANGES: ErrorSpec(409, 0),
    ErrorCode.PAYLOAD_TOO_LARGE: ErrorSpec(413, 1),
    ErrorCode.IMPORT_TOO_LARGE: ErrorSpec(413, 1),
    ErrorCode.RATE_LIMITED: ErrorSpec(429, 1),
    ErrorCode.ACCOUNT_LOCKED: ErrorSpec(429, 4),
    ErrorCode.REPO_NOT_FOUND: ErrorSpec(422, 6),
    ErrorCode.NOT_A_GIT_REPO: ErrorSpec(422, 6),
    ErrorCode.GIT_NOT_INSTALLED: ErrorSpec(503, 6),
    ErrorCode.GIT_TIMEOUT: ErrorSpec(504, 6),
    ErrorCode.GIT_ERROR: ErrorSpec(502, 6),
    ErrorCode.LLM_NOT_CONFIGURED: ErrorSpec(422, 7),
    ErrorCode.LLM_UNAVAILABLE: ErrorSpec(503, 7),
    ErrorCode.LLM_OUTPUT_INVALID: ErrorSpec(502, 7),
    ErrorCode.HANDOFF_BUDGET_TOO_SMALL: ErrorSpec(422, 2),
    ErrorCode.JOB_INTERRUPTED: ErrorSpec(500, 10),
    ErrorCode.DATABASE_NOT_READY: ErrorSpec(503, 10),
    ErrorCode.INTERNAL_ERROR: ErrorSpec(500, 10),
}


class ContextBridgeError(Exception):
    """A failure with a stable code and a message that is safe to show to the user."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.retry_after_seconds = retry_after_seconds

    @property
    def spec(self) -> ErrorSpec:
        return ERROR_SPECS[self.code]
