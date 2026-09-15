"""Imports, jobs, and proposals: the ingestion pipeline's wire format (PLAN §6.6, §14.1)."""

from typing import Any, Literal

from pydantic import Field

from contextbridge_core.schema.merge import MergeCounts, ProposedChange
from contextbridge_core.schema.primitives import CBModel, ItemId, Text500, UTCDateTime

ImportProviderChoice = Literal["auto", "heuristic", "anthropic", "openai_compatible"]
ImportSourceKind = Literal["paste", "file", "mcp", "package"]
ImportStatus = Literal["queued", "processing", "proposed", "applied", "rejected", "failed"]
JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
ProposalStatus = Literal[
    "pending", "applied", "partially_applied", "rejected", "superseded", "expired"
]

# 2 MB, matching §6.6's `imports.raw_bytes` CHECK and the API's import body-size limit (§18.8).
MAX_IMPORT_BYTES = 2 * 1024 * 1024

# 5 MB, PLAN §7.7's cap on an uploaded .contextbridge.json package.
MAX_PACKAGE_BYTES = 5 * 1024 * 1024


class InjectionFindingView(CBModel):
    rule: str = Field(min_length=1, max_length=40)
    severity: Literal["low", "medium", "high"]
    excerpt: Text500
    offset: int = Field(ge=0)


class ImportCreateRequest(CBModel):
    raw_text: str = Field(min_length=1, max_length=MAX_IMPORT_BYTES + 4096)
    source_kind: ImportSourceKind = "paste"
    filename: str | None = Field(default=None, max_length=255)
    conversation_ended_at: UTCDateTime | None = None
    provider: ImportProviderChoice = "auto"
    session_id: ItemId | None = None
    # Consent to send conversation text to a third-party provider (PLAN §19 Phase 6 Security).
    # Ignored, and unnecessary, for the heuristic provider, which never leaves the machine.
    consent: bool = False


class ImportStartResult(CBModel):
    import_id: str
    job_id: str


class PackageImportRequest(CBModel):
    """The raw ``.contextbridge.json`` text (PLAN §7.7) - a string, not a parsed object, so the
    5 MB size check and the integrity-hash check both happen against exactly the bytes that were
    uploaded, before any parsing."""

    raw_package: str = Field(min_length=1, max_length=MAX_PACKAGE_BYTES + 4096)


class ImportView(CBModel):
    id: str
    status: ImportStatus
    source_kind: ImportSourceKind
    filename: str | None = None
    provider: str
    model: str | None = None
    chunk_count: int = Field(ge=0)
    raw_bytes: int = Field(ge=0)
    redaction_counts: dict[str, int]
    injection_findings: list[InjectionFindingView]
    proposal_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: UTCDateTime
    completed_at: UTCDateTime | None = None


class JobView(CBModel):
    id: str
    kind: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    stage: str | None = None
    message: str | None = None
    result_ref: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: UTCDateTime
    started_at: UTCDateTime | None = None
    finished_at: UTCDateTime | None = None


class ProposalView(CBModel):
    id: str
    import_id: str | None = None
    status: ProposalStatus
    base_version: int = Field(ge=1)
    counts: MergeCounts
    changes: list[ProposedChange]
    created_at: UTCDateTime
    expires_at: UTCDateTime


ConflictResolutionChoice = Literal["keep_existing", "accept_incoming", "custom", "defer"]


class ConflictChoice(CBModel):
    """PLAN §9.8: the caller's decision for one CONFLICT-class change, at apply time. ``defer``
    (the default) leaves it as an unresolved `conflicts` row, resolved later via the conflicts
    API."""

    choice: ConflictResolutionChoice = "defer"
    custom_value: dict[str, Any] | None = None
    note: Text500 | None = None


class ApplyProposalRequest(CBModel):
    # AUTO/REVIEW changes to apply. CONFLICT changes are never listed here — see
    # `conflict_choices` — so this can now be empty when a proposal is nothing but conflicts.
    selected_change_ids: list[str] = Field(default_factory=list, max_length=1000)
    # A quarantined change is only ever eligible when its id also appears here: listing it in
    # `selected_change_ids` alone is not enough (PLAN §9.8's web channel policy).
    released_quarantine_ids: list[str] = Field(default_factory=list, max_length=1000)
    # change_id -> choice, for CONFLICT-class changes. Any CONFLICT change without an entry here
    # defaults to `defer`.
    conflict_choices: dict[str, ConflictChoice] = Field(default_factory=dict, max_length=1000)


class ApplyResult(CBModel):
    version: int = Field(ge=1)
    change_summary: dict[str, Any]


class RejectProposalRequest(CBModel):
    note: Text500 | None = None
