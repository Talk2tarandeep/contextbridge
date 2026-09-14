"""Output formatting for MCP tool results (PLAN §15.5's "Output rules").

Every read tool below is built from ``render_context``'s already-redacted, already-data-framed
Markdown (``domain.redact`` runs inside it) rather than from raw ``ProjectContext`` fields — the
adapter cannot import ``domain`` directly (import-linter), and re-deriving redaction here would
either duplicate it or, worse, silently skip it. Slicing sections out of trusted, already-safe text
is the one formatting approach available to a thin adapter that is still provably safe.

``ContextDiff``/``ChangesSince`` are the one exception this module does NOT reach for directly:
their ``FieldChange``/``DocumentDiff`` carry raw, unredacted stored values (by design — the same
shape the web UI's diff viewer uses, PLAN §10.3), so ``summarize_diff`` below keeps only structural
facts (item ids, which fields changed, enum-like status values) and drops every free-text value.
"""

from pydantic import BaseModel, Field

from contextbridge_core.schema.diff import ContextDiff

_SECTION_END_MARKERS = ("\n\n### ", "\n\n=== END PROJECT DATA ===")


def extract_section(markdown: str, heading: str) -> str | None:
    """The body text under ``### {heading}`` in a ``render_context`` Markdown document, or None
    if that section is empty (and so was omitted entirely)."""
    marker = f"### {heading}\n"
    start = markdown.find(marker)
    if start == -1:
        return None
    start += len(marker)
    end = len(markdown)
    for stop_marker in _SECTION_END_MARKERS:
        found = markdown.find(stop_marker, start)
        if found != -1:
            end = min(end, found)
    return markdown[start:end].strip()


def lines_matching(section_text: str | None, *needles: str) -> list[str]:
    """Lines of an extracted section containing any of ``needles`` (case-sensitive: the needles
    are the renderer's own ``[STATUS]`` markers, not user text)."""
    if not section_text:
        return []
    return [line for line in section_text.splitlines() if any(n in line for n in needles)]


class ItemChangeSummary(BaseModel):
    id: str
    status_change: tuple[str, str] | None = None
    changed_fields: list[str] = Field(default_factory=list)


class SectionChangeSummary(BaseModel):
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    modified: list[ItemChangeSummary] = Field(default_factory=list)


class DiffSummary(BaseModel):
    """A redaction-safe view of a ``ContextDiff``: item ids and which fields moved, never the
    field values themselves — those can hold anything a human or an import ever stored."""

    from_version: int | None = None
    to_version: int | None = None
    headline: str
    sections: dict[str, SectionChangeSummary]
    changed_documents: list[str]


def summarize_diff(diff: ContextDiff) -> DiffSummary:
    sections: dict[str, SectionChangeSummary] = {}
    for name, section in diff.sections.items():
        if section.is_empty():
            continue
        sections[name] = SectionChangeSummary(
            added=list(section.added),
            removed=list(section.removed),
            modified=[
                ItemChangeSummary(
                    id=item.id,
                    status_change=item.status_change,
                    changed_fields=[change.field for change in item.changed_fields],
                )
                for item in section.modified
            ],
        )
    changed_documents = [
        str(name) for name, doc in diff.documents.items() if doc.status != "unchanged"
    ]
    total_touched = sum(
        len(s.added) + len(s.removed) + len(s.modified) for s in sections.values()
    ) + len(changed_documents)
    headline = (
        f"{total_touched} item(s)/document(s) changed across {len(sections)} section(s)."
        if total_touched
        else "No changes."
    )
    return DiffSummary(
        from_version=diff.from_version,
        to_version=diff.to_version,
        headline=headline,
        sections=sections,
        changed_documents=changed_documents,
    )
