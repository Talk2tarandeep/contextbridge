"""Canonical JSON and content hashing (ADR-004).

Canonical JSON uses sorted keys, compact separators, and UTF-8. Combined with the canonical
ordering applied by ``ContextContent`` validation, equal knowledge always has an equal hash.
"""

import hashlib
import json

from pydantic import BaseModel


def canonical_json(model: BaseModel) -> str:
    return json.dumps(
        model.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def content_hash(content: BaseModel) -> str:
    """SHA-256 (lowercase hex) of the canonical JSON of a ``ContextContent``."""
    return sha256_hex(canonical_json(content))
