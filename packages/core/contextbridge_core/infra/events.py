"""The default ``EventPublisher`` (PLAN §19 Phase 17): nowhere to send events, so nothing happens.

Every adapter except ``apps/api`` uses this — MCP and the CLI have no live listener for
``context.version_created``/``git.synced``/``conflict.created``/``job.progress``/``job.done``, so
paying for a real publish (even a cheap one) on every commit would be pure waste for them.
"""

from typing import Any


class NullEventPublisher:
    def publish(self, *, project_id: str, event: str, data: dict[str, Any]) -> None:
        pass
