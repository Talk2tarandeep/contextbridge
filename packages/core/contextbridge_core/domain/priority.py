"""The priority system (PLAN §8).

Stored priority is status-based and deterministic, so it does not flood diffs with noise. It is
recomputed for every unlocked item on every commit (``recompute_priorities``); a human can pin an
item's priority with ``SetPriority`` (``priority_locked = True``), which this module then leaves
alone.

Two rows of the §8 table depend on more than the item's own fields: a ``NextAction`` needs to know
whether it is the first active one (or linked to an active task), and an ``ImportantFile`` needs to
know whether any of its linked tasks are active. Those are computed against the whole
``ContextContent``, which is why ``recompute_priorities`` takes the full content rather than one
item at a time.

Two cells the §8 table leaves unstated (a dropped ``Constraint``, ``StateNote``, or ``NextAction``)
are treated as ``low``, for consistency with every other section's terminal state (a dropped
``Requirement``, and a done or dropped ``Task``, are both ``low``).
"""

from typing import Final

from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.items import (
    Bug,
    Constraint,
    Decision,
    FailedAttempt,
    ImportantFile,
    ItemBase,
    NextAction,
    Preference,
    Requirement,
    StateNote,
    Task,
    TechStackItem,
)
from contextbridge_core.schema.primitives import PRIORITY_RANK, Priority

_SECURITY_CATEGORIES: Final = frozenset({"security", "compliance"})


def _rank(priority: Priority) -> int:
    return PRIORITY_RANK[priority]


def _highest(*priorities: Priority) -> Priority:
    return max(priorities, key=_rank)


def cap_hint(hint: Priority) -> Priority:
    """An LLM or agent hint, capped at ``high``: ``critical`` can only come from a rule or a
    human, so injected text cannot promote itself to the top of a handoff."""
    return "high" if _rank(hint) > _rank("high") else hint


def compute_priority(floor: Priority, hint: Priority | None) -> Priority:
    if hint is None:
        return floor
    return _highest(floor, cap_hint(hint))


_TASK_FLOOR: Final[dict[str, Priority]] = {
    "active": "critical",
    "blocked": "high",
    "pending": "medium",
    "done": "low",
    "dropped": "low",
}


def _task_floor(item: Task) -> Priority:
    return _TASK_FLOOR[item.status]


_BUG_FLOOR: Final[dict[str, Priority]] = {
    "critical": "critical",
    "high": "critical",
    "medium": "high",
    "low": "medium",
}


def _bug_floor(item: Bug) -> Priority:
    return "low" if item.status != "open" else _BUG_FLOOR[item.severity]


def _next_action_floor(
    item: NextAction, content: ContextContent, is_first_active: bool
) -> Priority:
    if item.status != "active":
        return "low"
    linked_to_active_task = item.related_task_id is not None and any(
        task.id == item.related_task_id and task.status == "active" for task in content.tasks
    )
    return "critical" if is_first_active or linked_to_active_task else "high"


def _constraint_floor(item: Constraint) -> Priority:
    if item.status != "active":
        return "low"
    return "critical" if item.category in _SECURITY_CATEGORIES else "high"


def _decision_floor(item: Decision) -> Priority:
    return "high" if item.status == "active" else "low"


def _failed_attempt_floor(item: FailedAttempt) -> Priority:
    return "high" if item.do_not_repeat else "medium"


_REQUIREMENT_FLOOR: Final[dict[str, Priority]] = {
    "active": "high",
    "met": "medium",
    "dropped": "low",
}


def _requirement_floor(item: Requirement) -> Priority:
    return _REQUIREMENT_FLOOR[item.status]


def _state_note_floor(item: StateNote) -> Priority:
    return "high" if item.status == "active" else "low"


def _important_file_floor(item: ImportantFile, content: ContextContent) -> Priority:
    active_task_ids = {task.id for task in content.tasks if task.status == "active"}
    linked = any(task_id in active_task_ids for task_id in item.related_task_ids)
    return "high" if linked else "medium"


def rule_floor(
    item: ItemBase, content: ContextContent, *, is_first_active_next_action: bool = False
) -> Priority:
    """The status-based floor for one item (§8), given the rest of the content for the items
    whose rule depends on other items."""
    if isinstance(item, Task):
        return _task_floor(item)
    if isinstance(item, Bug):
        return _bug_floor(item)
    if isinstance(item, NextAction):
        return _next_action_floor(item, content, is_first_active_next_action)
    if isinstance(item, Constraint):
        return _constraint_floor(item)
    if isinstance(item, Decision):
        return _decision_floor(item)
    if isinstance(item, FailedAttempt):
        return _failed_attempt_floor(item)
    if isinstance(item, Requirement):
        return _requirement_floor(item)
    if isinstance(item, StateNote):
        return _state_note_floor(item)
    if isinstance(item, ImportantFile):
        return _important_file_floor(item, content)
    if isinstance(item, TechStackItem):
        return "medium"
    if isinstance(item, Preference):
        return "low"
    raise TypeError(f"no priority rule for {type(item).__name__}")  # pragma: no cover


def recompute_priorities(content: ContextContent, hints: dict[str, Priority] | None = None) -> None:
    """Set ``.priority`` on every unlocked item in place (PLAN §10.2 step 6).

    ``hints`` carries a transient LLM/agent priority hint per item id, from the op that just
    touched it (PLAN §8). It is not stored, so it only affects the version being committed now;
    the next commit's recompute sees only the floor, unless a fresh hint arrives with it.
    """
    hints = hints or {}
    first_active_next_action = next(
        (action.id for action in content.next_actions if action.status == "active"), None
    )
    for item in content.iter_items():
        if item.priority_locked:
            continue
        is_first = isinstance(item, NextAction) and item.id == first_active_next_action
        floor = rule_floor(item, content, is_first_active_next_action=is_first)
        item.priority = compute_priority(floor, hints.get(item.id))
