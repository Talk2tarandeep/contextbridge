"""The full semantic diff between two ``ContextContent``s (PLAN §10.3), and "what changed while I
was gone" (PLAN §10.5). ``domain.diff.summarize_changes`` (Phase 5) stays the per-section *count*
stored on every version; these are the richer, field-level shapes ``GET /diff`` and
``GET /changes`` return.
"""

from typing import Any, Literal

from pydantic import Field

from contextbridge_core.schema.live import SessionSummary
from contextbridge_core.schema.primitives import CBModel, ItemId, SectionName

DocumentName = Literal["goal", "description", "architecture", "environment"]
DocumentStatus = Literal["unchanged", "set", "cleared", "modified"]


class FieldChange(CBModel):
    field: str = Field(min_length=1, max_length=64)
    before: Any
    after: Any


class ItemDiff(CBModel):
    id: ItemId
    # (before, after), only when the item has a `status`/`outcome`-like field and it changed.
    status_change: tuple[str, str] | None = None
    changed_fields: list[FieldChange] = Field(default_factory=list)


class SectionDiff(CBModel):
    added: list[ItemId] = Field(default_factory=list)
    removed: list[ItemId] = Field(default_factory=list)
    modified: list[ItemDiff] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.modified)


class DocumentDiff(CBModel):
    status: DocumentStatus
    before: Any
    after: Any


class ContextDiff(CBModel):
    """PLAN §10.3: a *net* change between any two versions — an item added and removed between
    them never appears here."""

    from_version: int | None = Field(default=None, ge=1)
    to_version: int | None = Field(default=None, ge=1)
    sections: dict[SectionName, SectionDiff]
    documents: dict[DocumentName, DocumentDiff]

    def is_empty(self) -> bool:
        return all(section.is_empty() for section in self.sections.values()) and all(
            document.status == "unchanged" for document in self.documents.values()
        )


class ChangesSince(CBModel):
    """PLAN §10.5. ``conflicts`` and ``git_findings`` are stubs until Phase 11 and Phase 10
    respectively — the same forward-compatible-empty pattern as ``LiveState`` (PLAN §7.5)."""

    since_version: int = Field(ge=1)
    to_version: int = Field(ge=1)
    diff: ContextDiff
    sessions: list[SessionSummary] = Field(default_factory=list)
