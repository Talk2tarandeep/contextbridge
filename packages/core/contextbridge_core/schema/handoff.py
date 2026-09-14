"""Handoff validation and the wire format for the handoff endpoints (PLAN §12.3, §14.1).

Phase 12 adds real budget packing (``domain.handoff.select_for_budget``) and the ``GIT_SYNCED`` /
``GIT_FINDINGS`` checks below; a handoff created without ``budget_tokens`` still renders every
active item, matching MVP-1.
"""

from typing import Literal

from pydantic import Field

from contextbridge_core.schema.primitives import (
    CBModel,
    HandoffTarget,
    ItemId,
    Text500,
    UTCDateTime,
)
from contextbridge_core.schema.snapshot import TokenEstimate

ValidationCheckId = Literal[
    "GOAL_PRESENT",
    "CURRENT_TASK_PRESENT",
    "NEXT_ACTION_PRESENT",
    "DECISIONS_HAVE_REASONS",
    "FAILURES_CAPTURED",
    "NO_UNRESOLVED_CONFLICTS",
    "NO_PENDING_PROPOSALS",
    "GIT_SYNCED",
    "GIT_FINDINGS",
    "BUDGET_FITS_MANDATORY",
]
Severity = Literal["info", "warning", "blocking"]


class ValidationCheck(CBModel):
    id: ValidationCheckId
    severity: Severity
    passed: bool
    message: Text500
    related_item_ids: list[ItemId] = Field(default_factory=list, max_length=200)


class ValidationResult(CBModel):
    ok: bool  # false iff a blocking check failed
    has_warnings: bool
    checks: list[ValidationCheck]
    minimum_budget_tokens: int | None = Field(default=None, ge=0)


class HandoffValidateRequest(CBModel):
    target: HandoffTarget
    budget_tokens: int | None = Field(default=None, ge=1)


class HandoffCreateRequest(CBModel):
    target: HandoffTarget
    budget_tokens: int | None = Field(default=None, ge=1)
    override_warnings: bool = False


class HandoffSummary(CBModel):
    id: str
    target: HandoffTarget
    budget_tokens: int | None = Field(default=None, ge=1)
    output_token_estimate: TokenEstimate
    full_context_token_estimate: TokenEstimate
    source_token_estimate: TokenEstimate | None = None
    quality_score: int = Field(ge=0, le=100)
    warnings_overridden: bool
    created_at: UTCDateTime


class HandoffDetail(HandoffSummary):
    content_markdown: str
    validation: list[ValidationCheck]


class ContextPreview(CBModel):
    """PLAN §15.5's ``get_project_context`` MCP tool: the same §12.4/§12.5 selection and rendering
    ``create_handoff`` produces, without storing a ``Handoff`` row — a read-only preview, not a
    handoff a human has chosen to hand off."""

    target: HandoffTarget
    budget_tokens: int | None = Field(default=None, ge=1)
    content_markdown: str
    output_token_estimate: TokenEstimate
    quality_score: int = Field(ge=0, le=100)
