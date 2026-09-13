"""Portable column types and constraint helpers (PLAN §6.1, ADR-002)."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, Dialect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

# JSON documents: JSONB on Postgres, JSON text on SQLite. SQL never queries inside them (§6.1).
JSONDocument = JSON().with_variant(JSONB(), "postgresql")

_SAFE_VALUE = re.compile(r"^[a-z0-9_.]+$")


class UTCDateTime(TypeDecorator[datetime]):
    """``TIMESTAMP WITH TIME ZONE`` that accepts only timezone-aware values and always returns UTC.

    SQLite has no time zone type, so values are stored there as naive UTC. Every value is
    converted to UTC first, so stored strings compare correctly in SQL (e.g. ``expires_at > :now``).
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetimes are not stored; pass a timezone-aware UTC value")
        value = value.astimezone(UTC)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value: Any | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        assert isinstance(value, datetime)
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def one_of(column: str, values: Iterable[str]) -> CheckConstraint:
    """``CHECK (column IN (...))``: the portable replacement for native enums (§6.1).

    The allowed values are kept in ``info`` so a test can verify each one fits its column.
    """
    allowed = tuple(values)
    if not allowed or not all(_SAFE_VALUE.match(value) for value in allowed):
        raise ValueError(f"unsafe or empty enum values for {column}: {allowed!r}")
    listed = ", ".join(f"'{value}'" for value in allowed)
    return CheckConstraint(
        f"{column} IN ({listed})", name=column, info={"column": column, "values": allowed}
    )
