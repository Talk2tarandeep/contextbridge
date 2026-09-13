"""Token estimation (PLAN §5, §12.6, ADR-011).

Every number is a labelled estimate. ``heuristic_v1`` is the offline default: no network call, no
tokenizer download. It is deliberately crude (about 4 characters per token, which is a common rule
of thumb for English text with Claude and GPT tokenizers). Phase 12 adds the handoff-specific
budget estimator that works on rendered Markdown; this one estimates the size of stored content.
"""

import math
from typing import Final

CHARS_PER_TOKEN: Final = 4


def estimate_tokens(text: str) -> int:
    """A rough, deterministic, offline token count (method ``heuristic_v1``)."""
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))
