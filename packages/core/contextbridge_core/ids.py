"""Prefixed ULID identifiers (ADR-003). IDs are always generated here, never by the database."""

from ulid import ULID

from contextbridge_core.schema.primitives import ID_PREFIXES


def new_id(prefix: str) -> str:
    """Return a new identifier such as ``task_01JA7XK3…`` for the given entity prefix."""
    if prefix not in ID_PREFIXES:
        raise ValueError(f"Unknown ID prefix {prefix!r}. Known prefixes: {sorted(ID_PREFIXES)}")
    return f"{prefix}_{ULID()}"
