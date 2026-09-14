"""Handoff validation and the wire format for the handoff endpoints (PLAN §12.3, §14.1).

MVP-1 is unbudgeted (PLAN §19 Phase 8 Build note: "Unbudgeted selection in priority order"), so a
handoff always renders every active item; ``budget_tokens`` only gates the single blocking check
(``BUDGET_FITS_MANDATORY``). Greedy budget packing and compact rendering for items that don't fit
arrive in MVP-2.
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
    "BUDGET_FITS_MANDATORY",
]
# GIT_SYNCED and GIT_FINDINGS (PLAN §12.3) stay out of this list until Phase 10 gives them a real
# Git state to check — there is no honest way to evaluate them before then.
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
