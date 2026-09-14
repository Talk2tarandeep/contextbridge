"""Turn MCP ``update_context`` typed changes into an ``ExtractionResult`` (PLAN §15.5), so the
ordinary §9 ``merge`` classifier can classify them exactly like chat-derived candidates — same
AUTO/REVIEW/CONFLICT/SKIP/QUARANTINE rules. Pure: ``head`` is read, never mutated or queried.
"""

from typing import Literal

from contextbridge_core.domain.normalize import simple_norm
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.extraction import (
    CandidateBug,
    CandidateConstraint,
    CandidateDecision,
    CandidateFailure,
    CandidateFile,
    CandidateNextAction,
    CandidateNote,
    CandidateRequirement,
    CandidateTask,
    Evidence,
    EvidencePosition,
    ExtractionResult,
)
from contextbridge_core.schema.mcp import (
    AddBug,
    AddDecision,
    AddFailedAttempt,
    AddFile,
    AddNextAction,
    AddNote,
    AddTask,
    AgentChange,
    SetBugStatus,
    SetTaskStatus,
)

_QUOTE_MAX = 280
# CandidateBug.severity is required; a status-only change has no opinion on it. Falling back to
# the existing bug's own severity avoids a spurious "severity changed" REVIEW (PLAN §9.5's bugs
# row); "medium" is a safe, non-silent fallback when no match is found — worst case, an unmatched
# claim lands in REVIEW instead of AUTO, never lost or wrong data.
_UNKNOWN_BUG_SEVERITY: Literal["medium"] = "medium"
BugSeverity = Literal["critical", "high", "medium", "low"]


def _evidence(order: int, quote: str) -> Evidence:
    return Evidence(quote=quote[:_QUOTE_MAX], position=EvidencePosition(chunk=0, order=order))


def _existing_bug_severity(head: ContextContent, bug_title: str) -> BugSeverity:
    target = simple_norm(bug_title)
    for bug in head.bugs:
        if simple_norm(bug.title) == target:
            return bug.severity
    return _UNKNOWN_BUG_SEVERITY


def agent_changes_to_extraction(
    changes: list[AgentChange], *, head: ContextContent
) -> ExtractionResult:
    tasks: list[CandidateTask] = []
    decisions: list[CandidateDecision] = []
    failures: list[CandidateFailure] = []
    bugs: list[CandidateBug] = []
    next_actions: list[CandidateNextAction] = []
    requirements: list[CandidateRequirement] = []
    constraints: list[CandidateConstraint] = []
    current_state: list[CandidateNote] = []
    preferences: list[CandidateNote] = []
    files: list[CandidateFile] = []

    for order, change in enumerate(changes):
        if isinstance(change, AddTask):
            tasks.append(
                CandidateTask(
                    title=change.title,
                    description=change.description,
                    status=change.status,
                    blocked_reason=change.blocked_reason,
                    related_files=change.related_files,
                    evidence=_evidence(order, change.title),
                )
            )
        elif isinstance(change, SetTaskStatus):
            # `merge`'s reopened=true exception (PLAN §9.5/§9.6) also requires the evidence quote
            # to carry a reopen signal ("reopen", "regress", ...) — real chat evidence naturally
            # does; a typed tool call has to say so explicitly to get the same, deliberate review
            # downgrade instead of a silent CONFLICT.
            quote = f"Reopening: {change.task_title}" if change.reopened else change.task_title
            tasks.append(
                CandidateTask(
                    title=change.task_title,
                    status=change.status,
                    blocked_reason=change.blocked_reason,
                    reopened=change.reopened,
                    evidence=_evidence(order, quote),
                )
            )
        elif isinstance(change, AddDecision):
            decisions.append(
                CandidateDecision(
                    key=change.key,
                    subject=change.subject,
                    decision=change.decision,
                    value=change.value,
                    reason=change.reason,
                    alternatives=change.alternatives,
                    change_type=change.change_type,
                    previous_value=change.previous_value,
                    evidence=_evidence(order, change.decision),
                )
            )
        elif isinstance(change, AddFailedAttempt):
            failures.append(
                CandidateFailure(
                    attempt=change.attempt,
                    outcome=change.outcome,
                    reason=change.reason,
                    recommendation=change.recommendation,
                    related_decision_key=change.related_decision_key,
                    evidence=_evidence(order, change.attempt),
                )
            )
        elif isinstance(change, AddBug):
            bugs.append(
                CandidateBug(
                    title=change.title,
                    description=change.description,
                    severity=change.severity,
                    related_files=change.related_files,
                    evidence=_evidence(order, change.title),
                )
            )
        elif isinstance(change, SetBugStatus):
            bugs.append(
                CandidateBug(
                    title=change.bug_title,
                    severity=_existing_bug_severity(head, change.bug_title),
                    status=change.status,
                    evidence=_evidence(order, change.bug_title),
                )
            )
        elif isinstance(change, AddNextAction):
            next_actions.append(
                CandidateNextAction(
                    text=change.text,
                    related_task_title=change.related_task_title,
                    evidence=_evidence(order, change.text),
                )
            )
        elif isinstance(change, AddFile):
            files.append(
                CandidateFile(
                    path=change.path, purpose=change.purpose, evidence=_evidence(order, change.path)
                )
            )
        else:
            assert isinstance(change, AddNote)
            evidence = _evidence(order, change.text)
            if change.section == "requirements":
                requirements.append(
                    CandidateRequirement(
                        text=change.text, category=change.category, evidence=evidence
                    )
                )
            elif change.section == "constraints":
                constraints.append(
                    CandidateConstraint(text=change.text, category="other", evidence=evidence)
                )
            elif change.section == "current_state":
                current_state.append(CandidateNote(text=change.text, evidence=evidence))
            else:
                preferences.append(CandidateNote(text=change.text, evidence=evidence))

    return ExtractionResult(
        tasks=tasks,
        decisions=decisions,
        failed_attempts=failures,
        bugs=bugs,
        next_actions=next_actions,
        requirements=requirements,
        constraints=constraints,
        current_state=current_state,
        preferences=preferences,
        important_files=files,
    )
