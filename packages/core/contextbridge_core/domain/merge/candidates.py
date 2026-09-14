"""Generic enumeration of every candidate in an ``ExtractionResult``, addressed the same way as a
``PriorityHint.ref`` (PLAN §7.6): ``"goal"`` for a single-valued document, ``"tasks[2]"`` for a
list item. Shared by the candidate injection/secret scanner and, potentially, by future merge
extensions; the two single-valued documents ``domain.merge.engine`` actually merges are included,
along with all eleven ``ContextContent`` item sections.

``architecture_summary``, ``architecture_components``, and ``environment`` are deliberately not
included: PLAN §19 Phase 6's acceptance criteria don't require them, and merging them is a
same-shape extension of the ``goal``/``description`` and item-section cases already here, not a new
mechanism — left for a later phase rather than half-built now.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

from contextbridge_core.schema.content import ITEM_SECTIONS
from contextbridge_core.schema.extraction import ExtractionResult

SINGLE_SECTIONS: Final[tuple[str, ...]] = ("goal", "description")


@dataclass(frozen=True)
class CandidateRef:
    ref: str
    section: str
    value: Any


def iter_candidates(ext: ExtractionResult) -> Iterator[CandidateRef]:
    for section in SINGLE_SECTIONS:
        value = getattr(ext, section)
        if value is not None:
            yield CandidateRef(ref=section, section=section, value=value)
    for section in ITEM_SECTIONS:
        for index, value in enumerate(getattr(ext, section)):
            yield CandidateRef(ref=f"{section}[{index}]", section=section, value=value)
