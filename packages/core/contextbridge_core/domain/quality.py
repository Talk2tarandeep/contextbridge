"""Context quality score (PLAN §13). Pure: every input is a value, not a repository call.

``content_score`` is a function of ``ContextContent`` alone (goal clarity, current state, tasks,
next action, decisions, failure memory — the six dimensions that still mean something read off an
old, immutable version). It is what ``ContextService._write_version`` freezes into
``ContextVersion.context_quality``. The full, live ``score`` additionally folds in
``git_consistency`` (only when a repo is linked) and the two penalties (unresolved conflicts, a
proposal stuck in review) — none of which make sense to freeze into a version row, since a
conflict can be resolved, or a proposal decided, long after the version that they were computed
against. That is why they live only in the ``QualityReport`` ``GET /context`` and ``GET /quality``
return, never in ``content_score``.

Every weighted average below is ``sum(weight * dimension) / sum(weight)``. Dropping a dimension's
weight from that sum (no repo linked → no ``git_consistency`` term) *is* the "rescale to 100"
PLAN §13 describes — dividing by a smaller sum-of-weights already renormalizes, so there is no
separate rescale step to perform.
"""

from datetime import datetime, timedelta
from typing import Final

from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.live import GitStateSummary, QualityDimension, QualityReport

GOAL_CLARITY_WEIGHT: Final = 15
CURRENT_STATE_WEIGHT: Final = 15
TASKS_WEIGHT: Final = 15
NEXT_ACTION_WEIGHT: Final = 15
DECISIONS_WEIGHT: Final = 15
FAILURE_MEMORY_WEIGHT: Final = 10
GIT_CONSISTENCY_WEIGHT: Final = 15

CONFLICT_PENALTY_PER: Final = 5
CONFLICT_PENALTY_MAX: Final = 20
STALE_PROPOSAL_PENALTY: Final = 5
STALE_PROPOSAL_AFTER: Final = timedelta(days=7)
TASK_UNTOUCHED_AFTER: Final = timedelta(days=14)
YOUNG_PROJECT_SESSIONS: Final = 3

_GOAL_WORD_BONUS_THRESHOLD: Final = 8
_NEXT_ACTION_WORD_BONUS_THRESHOLD: Final = 6


def _clamp(score: float) -> int:
    return max(0, min(100, round(score)))


def _goal_clarity(content: ContextContent) -> QualityDimension:
    goal = content.project.goal.text
    score = 0
    reasons: list[str] = []
    if goal:
        score += 60
        word_count = len(goal.split())
        if word_count >= _GOAL_WORD_BONUS_THRESHOLD:
            score += 20
        else:
            reasons.append(
                f"Goal is only {word_count} word(s); {_GOAL_WORD_BONUS_THRESHOLD}+ earns a "
                "clarity bonus."
            )
    else:
        reasons.append("No goal is set.")
    if content.project.description.text:
        score += 20
    else:
        reasons.append("No project description is set.")
    return QualityDimension(
        name="goal_clarity", weight=GOAL_CLARITY_WEIGHT, score=score, reasons=reasons
    )


def _current_state(content: ContextContent) -> QualityDimension:
    score = 0
    reasons: list[str] = []
    if any(note.status == "active" for note in content.current_state):
        score += 50
    else:
        reasons.append("No active current-state note.")
    if content.architecture.summary:
        score += 30
    else:
        reasons.append("No architecture summary.")
    env = content.environment
    if env.runtimes or env.services or env.env_var_names or env.notes:
        score += 20
    else:
        reasons.append("Environment is empty.")
    return QualityDimension(
        name="current_state", weight=CURRENT_STATE_WEIGHT, score=score, reasons=reasons
    )


def _tasks(content: ContextContent, now: datetime) -> QualityDimension:
    active = [task for task in content.tasks if task.status == "active"]
    score = 0
    reasons: list[str] = []
    if active:
        score += 50
    else:
        reasons.append("No active task.")

    stale = [task for task in active if now - task.provenance.updated_at > TASK_UNTOUCHED_AFTER]
    if not stale:
        score += 25
    else:
        reasons.append(
            f"{len(stale)} active task(s) untouched for over 14 days: "
            + ", ".join(task.id for task in stale[:5])
        )

    if active:
        with_files = [task for task in active if task.related_files]
        if len(with_files) / len(active) >= 0.5:
            score += 25
        else:
            reasons.append(
                f"Only {len(with_files)} of {len(active)} active task(s) list related files."
            )
    else:
        score += 25  # vacuously true: no active task means no task is missing related files

    return QualityDimension(name="tasks", weight=TASKS_WEIGHT, score=score, reasons=reasons)


def _next_action(content: ContextContent) -> QualityDimension:
    active = [action for action in content.next_actions if action.status == "active"]
    score = 0
    reasons: list[str] = []
    if active:
        score += 60
    else:
        reasons.append("No active next action.")

    qualifies = any(
        action.related_task_id is not None
        or len(action.text.split()) >= _NEXT_ACTION_WORD_BONUS_THRESHOLD
        for action in active
    )
    if qualifies:
        score += 40
    elif active:
        reasons.append(
            f"No active next action is linked to a task or has "
            f"{_NEXT_ACTION_WORD_BONUS_THRESHOLD}+ words."
        )

    return QualityDimension(
        name="next_action", weight=NEXT_ACTION_WEIGHT, score=score, reasons=reasons
    )


def _decisions(content: ContextContent) -> QualityDimension:
    active = [decision for decision in content.decisions if decision.status == "active"]
    if not active:
        return QualityDimension(
            name="decisions",
            weight=DECISIONS_WEIGHT,
            score=40,
            reasons=["No active decisions."],
        )

    with_reason = [decision for decision in active if decision.reason]
    with_alternatives = [decision for decision in active if decision.alternatives]
    share_reason = len(with_reason) / len(active)
    share_alternatives = len(with_alternatives) / len(active)
    score = _clamp(70 * share_reason + 30 * share_alternatives)

    reasons: list[str] = []
    missing_reason = len(active) - len(with_reason)
    if missing_reason:
        ids = [decision.id for decision in active if not decision.reason]
        reasons.append(
            f"{missing_reason} of {len(active)} active decision(s) have no reason "
            f"({', '.join(ids[:5])})."
        )
    missing_alternatives = len(active) - len(with_alternatives)
    if missing_alternatives:
        reasons.append(
            f"{missing_alternatives} of {len(active)} active decision(s) list no alternatives."
        )

    return QualityDimension(name="decisions", weight=DECISIONS_WEIGHT, score=score, reasons=reasons)


def _failure_memory(content: ContextContent, session_count: int) -> QualityDimension:
    failures = content.failed_attempts
    if not failures:
        if session_count < YOUNG_PROJECT_SESSIONS:
            return QualityDimension(
                name="failure_memory",
                weight=FAILURE_MEMORY_WEIGHT,
                score=70,
                reasons=["No failed attempts yet, but the project is young."],
            )
        return QualityDimension(
            name="failure_memory",
            weight=FAILURE_MEMORY_WEIGHT,
            score=0,
            reasons=["No failed attempts recorded despite several sessions."],
        )

    with_both = [f for f in failures if f.reason and f.recommendation]
    share = len(with_both) / len(failures)
    score = _clamp(50 + 50 * share)
    reasons: list[str] = []
    missing = len(failures) - len(with_both)
    if missing:
        reasons.append(
            f"{missing} of {len(failures)} failed attempt(s) lack a reason and/or recommendation."
        )
    return QualityDimension(
        name="failure_memory", weight=FAILURE_MEMORY_WEIGHT, score=score, reasons=reasons
    )


def _git_consistency(git: GitStateSummary) -> QualityDimension:
    warnings = sum(1 for finding in git.findings if finding.severity == "warning")
    errors = sum(1 for finding in git.findings if finding.severity == "error")
    score = max(0, 100 - 15 * warnings - 40 * errors)
    reasons: list[str] = []
    if warnings:
        reasons.append(f"{warnings} warning finding(s).")
    if errors:
        reasons.append(f"{errors} error finding(s).")
    return QualityDimension(
        name="git_consistency", weight=GIT_CONSISTENCY_WEIGHT, score=score, reasons=reasons
    )


def _weighted_average(dimensions: list[QualityDimension]) -> float:
    total_weight = sum(dimension.weight for dimension in dimensions)
    if total_weight == 0:
        return 0.0
    return sum(dimension.weight * dimension.score for dimension in dimensions) / total_weight


def compute_content_dimensions(
    content: ContextContent, now: datetime, session_count: int
) -> list[QualityDimension]:
    """The six dimensions computable from ``content`` alone (PLAN §13, minus Git)."""
    return [
        _goal_clarity(content),
        _current_state(content),
        _tasks(content, now),
        _next_action(content),
        _decisions(content),
        _failure_memory(content, session_count),
    ]


def compute_content_score(content: ContextContent, now: datetime, session_count: int) -> int:
    """The value stored as ``ContextVersion.context_quality`` (PLAN §13: "excludes Git")."""
    return _clamp(_weighted_average(compute_content_dimensions(content, now, session_count)))


def compute_quality(
    content: ContextContent,
    *,
    git: GitStateSummary | None,
    unresolved_conflicts: int,
    has_stale_pending_proposal: bool,
    session_count: int,
    now: datetime,
) -> QualityReport:
    """The full, live PLAN §13 report: content dimensions, plus Git consistency when a repo is
    linked, minus the two live penalties. ``content_score`` never includes Git or the penalties —
    see the module docstring for why."""
    content_dimensions = compute_content_dimensions(content, now, session_count)
    content_score = _clamp(_weighted_average(content_dimensions))

    dimensions = list(content_dimensions)
    if git is not None:
        dimensions.append(_git_consistency(git))

    penalty = min(unresolved_conflicts * CONFLICT_PENALTY_PER, CONFLICT_PENALTY_MAX)
    if has_stale_pending_proposal:
        penalty += STALE_PROPOSAL_PENALTY

    score = _clamp(_weighted_average(dimensions) - penalty)

    return QualityReport(
        score=score, content_score=content_score, penalty=penalty, dimensions=dimensions
    )
