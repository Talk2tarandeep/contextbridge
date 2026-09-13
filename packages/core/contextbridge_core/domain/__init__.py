"""Domain layer: pure functions (merge, diff, priority, quality, rendering).

No I/O, no database, no network, no clock or ID globals (PLAN §4.2). May import
``contextbridge_core.schema`` only; the layers contract in pyproject.toml enforces this.
"""
