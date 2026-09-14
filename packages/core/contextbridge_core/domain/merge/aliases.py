"""Normalization for matching, the value alias map, and decision-key inference (PLAN §9.3)."""

import re
from typing import Final

from contextbridge_core.domain.normalize import simple_norm

_STRIP_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_TRAILING_VERSION = re.compile(r"\s+v?\d[\d.]*$", re.IGNORECASE)

# Extendable per project in a later version (PLAN §9.3).
VALUE_ALIASES: Final[dict[str, str]] = {
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "pg": "postgresql",
    "psql": "postgresql",
    "mongo": "mongodb",
    "mongodb": "mongodb",
    "ws": "websocket",
    "websocket": "websocket",
    "websockets": "websocket",
    "http polling": "polling",
    "polling": "polling",
    "long polling": "polling",
}


def normalize_for_match(value: str) -> str:
    """``normalize_for_match(s)``: NFKC/casefold (via ``simple_norm``) -> strip a trailing version
    number -> strip punctuation -> collapse whitespace -> apply the value alias map."""
    text = _TRAILING_VERSION.sub("", simple_norm(value)).strip()
    text = " ".join(_STRIP_PUNCT.sub(" ", text).split())
    return VALUE_ALIASES.get(text, text)


# A seeded vocabulary (PLAN §9.3); "subject aliases" map a candidate's free-text subject to one of
# these when the extractor didn't supply a key.
_SUBJECT_ALIASES: Final[dict[str, str]] = {
    "db": "database.primary",
    "database": "database.primary",
    "datastore": "database.primary",
    "cache": "database.cache",
    "orm": "orm",
    "auth": "auth.method",
    "authentication": "auth.method",
    "api": "api.style",
    "api style": "api.style",
    "realtime": "realtime.transport",
    "real time": "realtime.transport",
    "transport": "realtime.transport",
    "queue": "queue.broker",
    "message queue": "queue.broker",
    "broker": "queue.broker",
    "frontend": "frontend.framework",
    "frontend framework": "frontend.framework",
    "backend": "backend.framework",
    "backend framework": "backend.framework",
    "testing": "testing.framework",
    "test framework": "testing.framework",
    "state": "state.management",
    "state management": "state.management",
    "deployment frontend": "deployment.frontend",
    "deployment backend": "deployment.backend",
}
_SLUG = re.compile(r"[^a-z0-9]+")


def _slugify(text: str) -> str:
    slug = _SLUG.sub("_", simple_norm(text)).strip("_")[:48]
    return slug or "unspecified"


def infer_decision_key(key: str | None, subject: str) -> str:
    """A candidate decision's key, given directly or inferred from its subject (PLAN §9.3)."""
    if key:
        return key
    alias = _SUBJECT_ALIASES.get(simple_norm(subject))
    return alias or f"custom.{_slugify(subject)}"
