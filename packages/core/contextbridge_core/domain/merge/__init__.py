"""Extraction merge (PLAN §9): normalization, matching, and the MVP-1 classifier.

``domain.merge.engine.merge`` is the single pure entry point; the other modules are its
implementation and are not meant to be imported directly by services.
"""

from contextbridge_core.domain.merge.engine import (
    MergeContext,
    concat_extractions,
    existing_item_fields,
    merge,
    op_from_entity,
    to_context_op,
)

__all__ = [
    "MergeContext",
    "concat_extractions",
    "existing_item_fields",
    "merge",
    "op_from_entity",
    "to_context_op",
]
