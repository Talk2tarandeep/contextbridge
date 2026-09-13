"""Wall clock. Services receive a clock instead of calling ``datetime.now`` (testable expiry)."""

from datetime import UTC, datetime


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
