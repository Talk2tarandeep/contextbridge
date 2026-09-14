"""Merge thresholds (PLAN §9.4). Constants, not settings: golden tests fail loudly if they move."""

from typing import Final

# section -> (duplicate/MATCH threshold, POSSIBLE-band floor). Below the floor is NEW. A floor of
# None means there is no POSSIBLE band: anything under the single threshold is NEW.
FUZZY_THRESHOLDS: Final[dict[str, tuple[int, int | None]]] = {
    "tasks": (88, 72),
    "bugs": (88, 72),
    "requirements": (90, 75),
    "constraints": (90, 75),
    "current_state": (90, 75),
    "next_actions": (90, 75),
    "preferences": (90, 75),
    "failed_attempts": (88, None),
    "goal": (88, None),
    "description": (88, None),
}
