"""Turn a ``.contextbridge.json`` package's content into an ``ExtractionResult`` (PLAN §7.7), so
the ordinary §9 ``merge`` classifier can classify a restored/migrated project exactly like
chat-derived candidates - same AUTO/REVIEW/CONFLICT/SKIP/QUARANTINE rules, same proposal-first
apply protocol. A package is untrusted input like any other: every text field is redacted for
secrets here, exactly as stage 2 of the ordinary import pipeline redacts raw text before
extraction (PLAN §7.7 "every text field is re-scanned for injection and secrets" - the injection
side is the caller's job via ``candidate_scan.scan_candidates`` on the returned result).

Only *active* decisions are converted: ``content.decisions`` carries the full supersede chain
(PLAN §7.3) so more than one candidate can share a ``key``, which the merge classifier isn't built
to replay - that is what version history/restore is for. Every other section has no such branching
identity, so every item present in the package (regardless of status - done, dropped, resolved,
...) becomes a candidate; a status that already matches a fresh project's absence of that item is
just a normal ``AUTO``-class add, and one that contradicts something already there is a normal
REVIEW/CONFLICT, exactly as if it had arrived via chat. ``architecture``/``environment`` are
excluded, matching every other merge-based write path (§9.2's own scope, unchanged since Phase 6).
"""

from contextbridge_core.domain.redact import redact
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
    CandidateTech,
    CandidateText,
    Evidence,
    EvidencePosition,
    ExtractionResult,
)

_QUOTE_MAX = 280


def _clean(text: str) -> str:
    return redact(text).text


def _evidence(order: int, quote: str) -> Evidence:
    return Evidence(
        quote=_clean(quote)[:_QUOTE_MAX], position=EvidencePosition(chunk=0, order=order)
    )


def package_content_to_extraction(content: ContextContent) -> ExtractionResult:
    order = 0

    def next_order() -> int:
        nonlocal order
        order += 1
        return order

    goal = (
        CandidateText(
            text=_clean(content.project.goal.text),
            evidence=_evidence(next_order(), content.project.goal.text),
        )
        if content.project.goal.text
        else None
    )
    description = (
        CandidateText(
            text=_clean(content.project.description.text),
            evidence=_evidence(next_order(), content.project.description.text),
        )
        if content.project.description.text
        else None
    )

    tasks = [
        CandidateTask(
            title=_clean(item.title),
            description=_clean(item.description) if item.description else None,
            status=item.status,
            blocked_reason=_clean(item.blocked_reason) if item.blocked_reason else None,
            related_files=list(item.related_files),
            evidence=_evidence(next_order(), item.title),
        )
        for item in content.tasks
    ]

    decisions = [
        CandidateDecision(
            key=item.key,
            subject=item.key,
            decision=_clean(item.decision),
            value=_clean(item.value_norm),
            reason=_clean(item.reason) if item.reason else None,
            alternatives=[_clean(alt) for alt in item.alternatives],
            evidence=_evidence(next_order(), item.decision),
        )
        for item in content.decisions
        if item.status == "active"
    ]

    failed_attempts = [
        CandidateFailure(
            attempt=_clean(item.attempt),
            outcome=item.outcome,
            reason=_clean(item.reason) if item.reason else None,
            recommendation=_clean(item.recommendation) if item.recommendation else None,
            related_decision_key=None,
            evidence=_evidence(next_order(), item.attempt),
        )
        for item in content.failed_attempts
    ]

    bugs = [
        CandidateBug(
            title=_clean(item.title),
            description=_clean(item.description) if item.description else None,
            severity=item.severity,
            status=item.status,
            related_files=list(item.related_files),
            evidence=_evidence(next_order(), item.title),
        )
        for item in content.bugs
    ]

    next_actions = [
        CandidateNextAction(
            text=_clean(item.text),
            related_task_title=None,
            evidence=_evidence(next_order(), item.text),
        )
        for item in content.next_actions
    ]

    requirements = [
        CandidateRequirement(
            text=_clean(item.text),
            category=item.category,
            status=item.status,
            evidence=_evidence(next_order(), item.text),
        )
        for item in content.requirements
    ]

    constraints = [
        CandidateConstraint(
            text=_clean(item.text),
            category=item.category,
            evidence=_evidence(next_order(), item.text),
        )
        for item in content.constraints
    ]

    current_state = [
        CandidateNote(text=_clean(item.text), evidence=_evidence(next_order(), item.text))
        for item in content.current_state
    ]

    preferences = [
        CandidateNote(text=_clean(item.text), evidence=_evidence(next_order(), item.text))
        for item in content.preferences
    ]

    tech_stack = [
        CandidateTech(
            name=_clean(item.name),
            category=item.category,
            version=item.version,
            evidence=_evidence(next_order(), item.name),
        )
        for item in content.tech_stack
    ]

    important_files = [
        CandidateFile(
            path=item.path,
            purpose=_clean(item.purpose) if item.purpose else None,
            evidence=_evidence(next_order(), item.path),
        )
        for item in content.important_files
    ]

    return ExtractionResult(
        goal=goal,
        description=description,
        tasks=tasks,
        decisions=decisions,
        failed_attempts=failed_attempts,
        bugs=bugs,
        next_actions=next_actions,
        requirements=requirements,
        constraints=constraints,
        current_state=current_state,
        preferences=preferences,
        tech_stack=tech_stack,
        important_files=important_files,
    )
