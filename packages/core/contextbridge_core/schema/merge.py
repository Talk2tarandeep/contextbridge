"""``ProposedChange``: the outcome of merging one candidate against the head (PLAN §9.7, §9.5).

All five classes are produced as of Phase 11: ``AUTO``, ``REVIEW``, ``SKIP``, ``QUARANTINE``
(injection or secret hit), and ``CONFLICT`` (contradicts the head; never applied automatically,
becomes a `conflicts` row — PLAN §9.9). ``op`` covers every shape a change needs to become a
``ContextOp`` (``domain.merge.engine.to_context_op``): a plain field update for the common "touches
an existing item" case, plus ``supersede_decision`` for the one case that must preserve history
(PLAN §9.5's decision-supersede rule) rather than overwrite in place.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from contextbridge_core.schema.extraction import Evidence
from contextbridge_core.schema.primitives import CBModel, ConflictKind, ItemId, SectionName, Text500

ChangeClass = Literal["AUTO", "REVIEW", "CONFLICT", "SKIP", "QUARANTINE"]
ChangeOp = Literal["add_item", "update_item_fields", "set_document", "supersede_decision"]
ChangeSection = SectionName | Literal["goal", "description"]
ChangeId = Annotated[str, StringConstraints(pattern=r"^chg_\d{4,6}$")]


class ProposedChange(CBModel):
    id: ChangeId
    cls: ChangeClass
    op: ChangeOp
    section: ChangeSection
    target_id: ItemId | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any]
    reason_code: str = Field(min_length=1, max_length=40)
    message: Text500
    evidence: Evidence | None = None
    conflict_kind: ConflictKind | None = None
    fingerprint: str = Field(min_length=64, max_length=64)


class MergeCounts(CBModel):
    auto: int = Field(default=0, ge=0)
    review: int = Field(default=0, ge=0)
    conflict: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    quarantined: int = Field(default=0, ge=0)
    # Chunk indices where extraction failed even after the one repair retry (PLAN §9.1). Stored
    # here rather than as its own `proposals` column, since §6.6 fixed that table's columns.
    chunks_failed: list[int] = Field(default_factory=list, max_length=10_000)
