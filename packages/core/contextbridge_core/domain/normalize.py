"""Text normalization shared by the merge and storage layers.

``simple_norm`` is the base step only: Unicode-fold, casefold, collapse whitespace. It is what
populates the database's ``*_norm`` columns (title_norm, attempt_norm, ...) used for exact and
near-duplicate lookups. Phase 6's ``merge/aliases.normalize_for_match`` (PLAN §9.3) builds on this
same base step and additionally strips punctuation and applies the value alias map (postgres ->
postgresql, and so on) — that extra vocabulary belongs to merge, not to plain storage.
"""

import unicodedata


def simple_norm(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(folded.split())
