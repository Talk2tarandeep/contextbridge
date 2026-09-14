"""``ProposedChange``: the outcome of merging one candidate against the head (PLAN §9.7).

MVP-1 simplification (PLAN §19 Phase 6 Build note): only four classes are ever produced —
``AUTO`` (new), ``REVIEW`` (touches an existing item), ``SKIP`` (duplicate), and ``QUARANTINE``
(injection or secret hit). ``CONFLICT`` stays in the schema for forward compatibility with the full
§9.5 rules (Phase 11), but ``domain.merge`` never emits it yet. For the same reason ``op`` is
narrowed to the three shapes MVP-1 actually needs, each converted 1:1 to the matching ``ContextOp``
by ``domain.merge.apply.to_context_op``: a full ``supersede``/``set_status`` vocabulary is
unnecessary while every "touches existing" case is represented as a plain field update.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from contextbridge_core.schema.extraction import Evidence
from contextbridge_core.schema.primitives import CBModel, ConflictKind, ItemId, SectionName, Text500

ChangeClass = Literal["AUTO", "REVIEW", "CONFLICT", "SKIP", "QUARANTINE"]
ChangeOp = Literal["add_item", "update_item_fields", "set_document"]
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
