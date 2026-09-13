"""ContextPackage: the portable ``.contextbridge.json`` (PLAN §7.7).

Integrity is not authenticity: ``integrity.content_hash`` detects corruption and naive tampering
but packages are unsigned in the MVP. Importing a package is always treated as untrusted input.
"""

from typing import Literal, Self

from pydantic import Field, NonNegativeInt, model_validator

from contextbridge_core.schema.canonical import content_hash
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.live import (
    ConflictSummary,
    GitStateSummary,
    QualityReport,
    SessionSummary,
)
from contextbridge_core.schema.primitives import (
    CBModel,
    HandoffTarget,
    ItemId,
    SectionName,
    Sha256Hex,
    Text40,
    Text80,
    UTCDateTime,
)
from contextbridge_core.schema.snapshot import VersionMeta

PACKAGE_FORMAT: Literal["contextbridge.package"] = "contextbridge.package"


class PackageLive(CBModel):
    sessions: list[SessionSummary] = Field(default_factory=list, max_length=200)
    open_conflicts: list[ConflictSummary] = Field(default_factory=list, max_length=500)
    git: GitStateSummary | None = None
    quality: QualityReport | None = None


class HandoffInfo(CBModel):
    target: HandoffTarget
    budget_tokens: int | None = Field(default=None, ge=1)
    included_item_ids: list[ItemId] = Field(default_factory=list, max_length=5000)
    omitted: dict[SectionName, NonNegativeInt] = Field(default_factory=dict)
    instructions_version: Text40
    rendered_markdown_sha256: Sha256Hex


class PackageIntegrity(CBModel):
    content_hash: Sha256Hex


class ContextPackage(CBModel):
    format: Literal["contextbridge.package"]
    format_version: Literal["1.0"]
    generator: Text80
    exported_at: UTCDateTime
    meta: VersionMeta
    content: ContextContent
    live: PackageLive = Field(default_factory=PackageLive)
    handoff: HandoffInfo | None = None
    integrity: PackageIntegrity

    @model_validator(mode="after")
    def _check_integrity(self) -> Self:
        actual = content_hash(self.content)
        if self.integrity.content_hash != actual:
            raise ValueError(
                f"integrity.content_hash does not match the content (expected {actual}); "
                "the package is corrupted or was modified"
            )
        if self.meta.content_hash != actual:
            raise ValueError(f"meta.content_hash does not match the content (expected {actual})")
        if self.handoff is not None:
            known = {item.id for item in self.content.iter_items()}
            unknown = [
                item_id for item_id in self.handoff.included_item_ids if item_id not in known
            ]
            if unknown:
                raise ValueError(
                    f"handoff.included_item_ids contains unknown ids: {', '.join(unknown[:5])}"
                )
        return self
