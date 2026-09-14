"""``merge``: the pure function that turns one import into a list of ``ProposedChange``s
(PLAN §9.2). Same inputs, same output, always — no I/O, no clock, no randomness.

Phase 11 implements the full §9.5 exhaustive classification table: the task status transition
matrix, decision supersede/revert/conflict, the staleness rule, failure-repeat detection (§9.6.1),
``TECH_CONTRADICTS_DECISION``, and the rest. Only ``goal``/``description`` (documents) and the
eleven ``ContextContent`` item sections are merged; ``architecture``/``environment`` stay out
(``domain.merge.candidates`` explains why — not required by any Phase 6 or Phase 11 acceptance
criterion, and a same-shape extension of what's here rather than a new mechanism).

One deliberately deferred sub-rule: §9.5's next_actions row also describes the system *suggesting*
`dropped` for existing next actions whose linked task is now done. That is not a per-candidate
classification (nothing in the import proposes it) but a separate "scan the head for stale links"
pass, and no Phase 11 acceptance criterion exercises it — left for later rather than half-built now.
"""

import hashlib
import itertools
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from rapidfuzz import fuzz

from contextbridge_core.domain.merge.aliases import infer_decision_key, normalize_for_match
from contextbridge_core.domain.merge.config import FUZZY_THRESHOLDS
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.extraction import Evidence, ExtractionResult
from contextbridge_core.schema.merge import ProposedChange
from contextbridge_core.schema.ops import (
    AddItem,
    ContextOp,
    SetDocument,
    SupersedeDecision,
    UpdateItemFields,
)
from contextbridge_core.schema.primitives import AgentKind, ConflictKind
from contextbridge_core.schema.text import normalize_rel_path

_EXACT_SECTIONS: Final = frozenset({"decisions", "important_files", "tech_stack"})
_TEXT_ATTR: Final[dict[str, str]] = {
    "tasks": "title",
    "bugs": "title",
    "requirements": "text",
    "constraints": "text",
    "current_state": "text",
    "next_actions": "text",
    "preferences": "text",
    "failed_attempts": "attempt",
    "tech_stack": "name",
}
# Sections merged here, in the order changes are emitted (documents first, then every item
# section). Matches `schema.content.ITEM_SECTIONS`.
_ITEM_SECTIONS: Final = (
    "tech_stack", "requirements", "constraints", "current_state", "next_actions",
    "preferences", "tasks", "decisions", "failed_attempts", "bugs", "important_files",
)  # fmt: skip

_REOPEN_SIGNALS: Final = ("reopen", "regress", "broke again", "not actually done", "still failing")
_PRIMARY_DB_VALUES: Final = frozenset(
    {"postgresql", "mysql", "mariadb", "sqlite", "mongodb", "dynamodb", "cockroachdb"}
)
_FAILURE_REPEAT_LEXICAL_THRESHOLD: Final = 80

# PLAN §9.5's task status transition matrix: (head_status, incoming_status) -> (class, reason).
# The done-row's three CONFLICT cells are downgraded to REVIEW `TASK_REOPENED` at classify time
# when the candidate carries `reopened=true` *and* its evidence contains a reopen signal.
_TASK_TRANSITIONS: Final[dict[tuple[str, str], tuple[str, str]]] = {
    ("pending", "pending"): ("SKIP", "TASK_STATUS_UNCHANGED"),
    ("pending", "active"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("pending", "blocked"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("pending", "done"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("pending", "dropped"): ("REVIEW", "TASK_DROPPED_REVIEW"),
    ("active", "pending"): ("REVIEW", "TASK_DEPRIORITIZED"),
    ("active", "active"): ("SKIP", "TASK_STATUS_UNCHANGED"),
    ("active", "blocked"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("active", "done"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("active", "dropped"): ("REVIEW", "TASK_DROPPED_REVIEW"),
    ("blocked", "pending"): ("REVIEW", "TASK_UNBLOCKED_REVIEW"),
    ("blocked", "active"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("blocked", "blocked"): ("SKIP", "TASK_STATUS_UNCHANGED"),
    ("blocked", "done"): ("AUTO", "TASK_STATUS_ADVANCED"),
    ("blocked", "dropped"): ("REVIEW", "TASK_DROPPED_REVIEW"),
    ("done", "pending"): ("CONFLICT", "TASK_STATUS_CONFLICT"),
    ("done", "active"): ("CONFLICT", "TASK_STATUS_CONFLICT"),
    ("done", "blocked"): ("CONFLICT", "TASK_STATUS_CONFLICT"),
    ("done", "done"): ("SKIP", "TASK_STATUS_UNCHANGED"),
    ("done", "dropped"): ("REVIEW", "TASK_DROPPED_REVIEW"),
    ("dropped", "pending"): ("REVIEW", "TASK_REVIVED"),
    ("dropped", "active"): ("REVIEW", "TASK_REVIVED"),
    ("dropped", "blocked"): ("REVIEW", "TASK_REVIVED"),
    ("dropped", "done"): ("REVIEW", "TASK_REVIVED"),
    ("dropped", "dropped"): ("SKIP", "TASK_STATUS_UNCHANGED"),
}


@dataclass(frozen=True)
class MergeContext:
    """PLAN §9.2. ``conversation_ended_at`` drives the staleness rule (§9.5); ``agent``/
    ``session_id`` are carried through to evidence and provenance, not used by classification
    itself."""

    conversation_ended_at: datetime | None = None
    session_id: str | None = None
    agent: AgentKind | None = None


def _valid_path(path: str) -> bool:
    try:
        normalize_rel_path(path)
        return True
    except ValueError:
        return False


def _norm_key_for_candidate(section: str, item: Any) -> str:
    if section == "decisions":
        return infer_decision_key(item.key, item.subject)
    if section == "important_files":
        try:
            return normalize_rel_path(item.path)
        except ValueError:
            # Invalid paths are reported as SKIP `INVALID_PATH` by `merge`'s main loop; reduction
            # (which runs first) just needs *some* stable key so it doesn't crash on one.
            return str(item.path)
    return normalize_for_match(getattr(item, _TEXT_ATTR[section]))


def _norm_key_for_stored(section: str, item: Any) -> str:
    if section == "decisions":
        return str(item.key)
    if section == "important_files":
        return str(item.path)
    return normalize_for_match(getattr(item, _TEXT_ATTR[section]))


def _order_of(candidate: Any) -> tuple[int, int]:
    position = candidate.evidence.position
    return (position.chunk, position.order)


def _merge_duplicate(old: Any, new: Any) -> Any:
    """Within-import reduction (PLAN §9.6.2): the later statement wins; list-like fields and a few
    optional text fields are unioned from whichever side is missing them."""
    winner, other = (new, old) if _order_of(new) >= _order_of(old) else (old, new)
    updates: dict[str, Any] = {}
    for list_field in ("alternatives", "related_files"):
        if hasattr(winner, list_field):
            combined = [*getattr(other, list_field, []), *getattr(winner, list_field)]
            updates[list_field] = list(dict.fromkeys(combined))
    for text_field in ("reason", "recommendation", "description", "blocked_reason"):
        if hasattr(winner, text_field) and not getattr(winner, text_field):
            fallback = getattr(other, text_field, None)
            if fallback:
                updates[text_field] = fallback
    if hasattr(winner, "value") and hasattr(other, "value"):
        old_norm = normalize_for_match(other.value)
        new_norm = normalize_for_match(winner.value)
        if old_norm != new_norm:
            note = f"CHANGED_WITHIN_SESSION: {other.value} → {winner.value}"
            existing_reason = updates.get("reason", winner.reason)
            updates["reason"] = f"{existing_reason}\n{note}" if existing_reason else note
    return winner.model_copy(update=updates) if updates else winner


def _reduce_section(section: str, items: list[Any]) -> list[Any]:
    kept: list[Any] = []
    for item in items:
        key = _norm_key_for_candidate(section, item)
        match_index: int | None = None
        if section in _EXACT_SECTIONS:
            for index, existing in enumerate(kept):
                if _norm_key_for_candidate(section, existing) == key:
                    match_index = index
                    break
        else:
            threshold = FUZZY_THRESHOLDS.get(section, (88, None))[0]
            for index, existing in enumerate(kept):
                score = fuzz.token_set_ratio(key, _norm_key_for_candidate(section, existing))
                if score >= threshold:
                    match_index = index
                    break
        if match_index is None:
            kept.append(item)
        else:
            kept[match_index] = _merge_duplicate(kept[match_index], item)
    return kept


_LIST_FIELDS: Final = (
    "architecture_components", "tech_stack", "requirements", "constraints", "current_state",
    "next_actions", "preferences", "tasks", "decisions", "failed_attempts", "bugs",
    "important_files", "priority_hints",
)  # fmt: skip
_SINGLE_FIELDS: Final = ("goal", "description", "architecture_summary")
_ENVIRONMENT_LIST_FIELDS: Final = ("runtimes", "services", "env_var_names")


def concat_extractions(results: list[ExtractionResult]) -> ExtractionResult:
    """Flatten several chunks' ``ExtractionResult``s into one (PLAN §9.1, between stages 8 and 9).
    Pure concatenation: candidates repeated across overlapping chunk boundaries are exactly what
    ``reduce_within_import`` (stage 10) then collapses, so there is no special-casing here."""
    if not results:
        return ExtractionResult()
    combined = results[0]
    for extra in results[1:]:
        updates: dict[str, Any] = {
            field: [*getattr(combined, field), *getattr(extra, field)] for field in _LIST_FIELDS
        }
        for field in _SINGLE_FIELDS:
            if getattr(combined, field) is None:
                updates[field] = getattr(extra, field)
        env_updates = {
            field: [*getattr(combined.environment, field), *getattr(extra.environment, field)]
            for field in _ENVIRONMENT_LIST_FIELDS
        }
        updates["environment"] = combined.environment.model_copy(update=env_updates)
        combined = combined.model_copy(update=updates)
    return combined


def reduce_within_import(ext: ExtractionResult) -> ExtractionResult:
    """PLAN §9.6.2: collapse candidates within one import that refer to the same entity, before
    matching any of them against the head."""
    updates = {
        section: _reduce_section(section, getattr(ext, section)) for section in _ITEM_SECTIONS
    }
    return ext.model_copy(update=updates)


@dataclass(frozen=True)
class _Match:
    item: Any
    confident: bool  # False means the score only cleared the POSSIBLE floor, not the MATCH bar


def _find_head_match(section: str, candidate: Any, head_items: list[Any]) -> _Match | None:
    key = _norm_key_for_candidate(section, candidate)
    if section in _EXACT_SECTIONS:
        for item in head_items:
            if _norm_key_for_stored(section, item) == key:
                return _Match(item, confident=True)
        return None
    threshold, floor = FUZZY_THRESHOLDS.get(section, (88, None))
    cutoff = floor if floor is not None else threshold
    best: Any = None
    best_score: float = -1.0
    for item in head_items:
        score = fuzz.token_set_ratio(key, _norm_key_for_stored(section, item))
        if score > best_score:
            best, best_score = item, score
    if best is None or best_score < cutoff:
        return None
    return _Match(best, confident=best_score >= threshold)


_STEM_MIN_LENGTH: Final = 4


def _same_word_stem(value_norm: str, token: str) -> bool:
    """A loose stem match (`poll` / `polling`) for §9.6.1's structural check: PLAN's own example
    pairs a failure attempt written as a verb ("Poll /alerts every 5 seconds") against a decision
    value written as a noun ("polling") — an exact token match would miss that pair entirely."""
    if len(value_norm) < _STEM_MIN_LENGTH or len(token) < _STEM_MIN_LENGTH:
        return value_norm == token
    return token.startswith(value_norm) or value_norm.startswith(token)


def _failure_repeat_match(
    *,
    candidate_norm: str,
    decision_key: str | None,
    value_norm: str | None,
    failed_attempts: list[Any],
) -> Any | None:
    """PLAN §9.6.1: a candidate task, next action, or decision repeats a `do_not_repeat` failure."""
    for failure in failed_attempts:
        if not failure.do_not_repeat:
            continue
        attempt_norm = normalize_for_match(failure.attempt)
        if (
            decision_key is not None
            and value_norm is not None
            and failure.related_decision_key == decision_key
            and any(_same_word_stem(value_norm, token) for token in attempt_norm.split())
        ):
            return failure
        if fuzz.token_set_ratio(candidate_norm, attempt_norm) >= _FAILURE_REPEAT_LEXICAL_THRESHOLD:
            return failure
    return None


def _has_reopen_signal(evidence: Evidence) -> bool:
    quote = evidence.quote.casefold()
    return any(signal in quote for signal in _REOPEN_SIGNALS)


def _repeat_message(failure: Any) -> str:
    return f"This repeats a rejected approach ({failure.id}): {failure.reason or failure.attempt}."


def _possible_dup_message(title: str) -> str:
    return f"Possible duplicate of “{title}”."


def _candidate_fields(section: str, candidate: Any) -> dict[str, Any]:
    if section == "tasks":
        blocked_reason = candidate.blocked_reason
        if candidate.status == "blocked" and not blocked_reason:
            blocked_reason = "No reason given in the import."
        return {
            "title": candidate.title,
            "description": candidate.description,
            "status": candidate.status,
            "blocked_reason": blocked_reason,
            "related_files": [path for path in candidate.related_files if _valid_path(path)],
        }
    if section == "bugs":
        return {
            "title": candidate.title,
            "description": candidate.description,
            "severity": candidate.severity,
            "status": candidate.status,
            "related_files": [path for path in candidate.related_files if _valid_path(path)],
        }
    if section == "decisions":
        return {
            "key": infer_decision_key(candidate.key, candidate.subject),
            "decision": candidate.decision,
            "value_norm": normalize_for_match(candidate.value),
            "reason": candidate.reason,
            "alternatives": candidate.alternatives,
        }
    if section == "failed_attempts":
        return {
            "attempt": candidate.attempt,
            "outcome": candidate.outcome,
            "reason": candidate.reason,
            "recommendation": candidate.recommendation,
            "related_decision_key": candidate.related_decision_key,
        }
    if section == "requirements":
        return {"text": candidate.text, "category": candidate.category, "status": candidate.status}
    if section == "constraints":
        return {"text": candidate.text, "category": candidate.category}
    if section in ("current_state", "preferences"):
        return {"text": candidate.text}
    if section == "next_actions":
        return {"text": candidate.text}
    if section == "tech_stack":
        return {
            "name": candidate.name, "category": candidate.category, "version": candidate.version,
        }  # fmt: skip
    if section == "important_files":
        return {"path": normalize_rel_path(candidate.path), "purpose": candidate.purpose}
    raise ValueError(section)  # pragma: no cover - every section is handled above


def existing_item_fields(section: str, item: Any) -> dict[str, Any]:
    if section == "tasks":
        return {
            "title": item.title, "description": item.description, "status": item.status,
            "blocked_reason": item.blocked_reason, "related_files": item.related_files,
        }  # fmt: skip
    if section == "bugs":
        return {
            "title": item.title, "description": item.description, "severity": item.severity,
            "status": item.status, "related_files": item.related_files,
        }  # fmt: skip
    if section == "decisions":
        return {
            "key": item.key, "decision": item.decision, "value_norm": item.value_norm,
            "reason": item.reason, "alternatives": item.alternatives,
        }  # fmt: skip
    if section == "failed_attempts":
        return {
            "attempt": item.attempt, "outcome": item.outcome, "reason": item.reason,
            "recommendation": item.recommendation,
            "related_decision_key": item.related_decision_key,
        }  # fmt: skip
    if section == "requirements":
        return {"text": item.text, "category": item.category, "status": item.status}
    if section == "constraints":
        return {"text": item.text, "category": item.category}
    if section in ("current_state", "preferences", "next_actions"):
        return {"text": item.text}
    if section == "tech_stack":
        return {"name": item.name, "category": item.category, "version": item.version}
    if section == "important_files":
        return {"path": item.path, "purpose": item.purpose}
    raise ValueError(section)  # pragma: no cover - every section is handled above


def _resolve_related_task(after: dict[str, Any], candidate: Any, head: ContextContent) -> None:
    title = getattr(candidate, "related_task_title", None)
    if not title or not head.tasks:
        return
    best: Any = None
    best_score: float = -1.0
    for task in head.tasks:
        score = fuzz.token_set_ratio(normalize_for_match(title), normalize_for_match(task.title))
        if score > best_score:
            best, best_score = task, score
    if best is not None and best_score >= 88:
        after["related_task_id"] = best.id


def _fingerprint(section: str, target_id: str | None, after: dict[str, Any]) -> str:
    payload = json.dumps(
        {"section": section, "target_id": target_id, "after": after}, sort_keys=True, default=str
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _change(
    n: int,
    cls: str,
    op: str,
    section: str,
    target_id: str | None,
    before: dict[str, Any] | None,
    after: dict[str, Any],
    reason_code: str,
    message: str,
    evidence: Evidence | None,
    conflict_kind: ConflictKind | None = None,
) -> ProposedChange:
    return ProposedChange(
        id=f"chg_{n:04d}",
        cls=cls,  # type: ignore[arg-type]
        op=op,  # type: ignore[arg-type]
        section=section,  # type: ignore[arg-type]
        target_id=target_id,
        before=before,
        after=after,
        reason_code=reason_code,
        message=message,
        evidence=evidence,
        conflict_kind=conflict_kind,
        fingerprint=_fingerprint(section, target_id, after),
    )


def _classify_document(
    field: str, candidate: Any, head: ContextContent, n: int, flagged: bool
) -> ProposedChange:
    """goal/description (PLAN §9.5 "Other sections"). Head empty -> AUTO; similar -> SKIP;
    otherwise goal is never replaced silently (CONFLICT); description just needs a human."""
    existing = getattr(head.project, field)
    after = {"text": candidate.text}
    if flagged:
        return _change(
            n, "QUARANTINE", "set_document", field, None, None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip
    if not existing.text:
        return _change(
            n, "AUTO", "set_document", field, None, None, after,
            f"{field.upper()}_NEW", f"New {field}.", candidate.evidence,
        )  # fmt: skip
    threshold = FUZZY_THRESHOLDS[field][0]
    similar = fuzz.token_set_ratio(
        normalize_for_match(candidate.text), normalize_for_match(existing.text)
    )
    before = {"text": existing.text}
    if similar >= threshold:
        return _change(
            n, "SKIP", "set_document", field, None, before, after,
            f"{field.upper()}_DUPLICATE", "Same as the current value.", candidate.evidence,
        )  # fmt: skip
    if field == "goal":
        return _change(
            n, "CONFLICT", "set_document", field, None, before, after,
            "GOAL_CONFLICT", "The goal is never replaced silently; review the proposed change.",
            candidate.evidence, conflict_kind="goal",
        )  # fmt: skip
    return _change(
        n, "REVIEW", "set_document", field, None, before, after,
        f"{field.upper()}_CHANGE", f"Replaces the current {field}.", candidate.evidence,
    )  # fmt: skip


def _classify_decision(
    candidate: Any, head_items: list[Any], head: ContextContent, n: int, flagged: bool
) -> ProposedChange:
    """PLAN §9.5's decisions table, plus the §9.6.1 failure-repeat precedence rule."""
    key = infer_decision_key(candidate.key, candidate.subject)
    value_norm = normalize_for_match(candidate.value)
    after = _candidate_fields("decisions", candidate)
    active = next((d for d in head_items if d.key == key and d.status == "active"), None)

    if flagged:
        op = "update_item_fields" if active is not None else "add_item"
        return _change(
            n, "QUARANTINE", op, "decisions", active.id if active else None,
            existing_item_fields("decisions", active) if active else None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip

    failure = _failure_repeat_match(
        candidate_norm=normalize_for_match(candidate.decision),
        decision_key=key,
        value_norm=value_norm,
        failed_attempts=head.failed_attempts,
    )
    if failure is not None:
        op = "update_item_fields" if active is not None else "add_item"
        return _change(
            n, "CONFLICT", op, "decisions", active.id if active else None,
            existing_item_fields("decisions", active) if active else None, after,
            "FAILURE_REPEAT",
            _repeat_message(failure),
            candidate.evidence, conflict_kind="failure_repeat",
        )  # fmt: skip

    if active is None:
        # No active decision with this key. A superseded/reverted one with the *same* value means
        # the old approach is being reintroduced, which deserves a human's attention.
        reintroduced = next(
            (
                d for d in head_items
                if d.key == key and d.status != "active" and d.value_norm == value_norm
            ),
            None,
        )  # fmt: skip
        if reintroduced is not None:
            return _change(
                n, "REVIEW", "add_item", "decisions", None, None, after,
                "DECISION_REINTRODUCED",
                f"This matches a previously superseded decision ({reintroduced.id}).",
                candidate.evidence,
            )  # fmt: skip
        return _change(
            n, "AUTO", "add_item", "decisions", None, None, after,
            "DECISION_NEW", "New decision.", candidate.evidence,
        )  # fmt: skip

    before = existing_item_fields("decisions", active)
    if value_norm == active.value_norm:
        return _change(
            n, "SKIP", "update_item_fields", "decisions", active.id, before, after,
            "DECISION_DUPLICATE", "Matches the active decision.", candidate.evidence,
        )  # fmt: skip

    if candidate.change_type in ("change", "revert") and (
        candidate.previous_value is not None
        and normalize_for_match(candidate.previous_value) == active.value_norm
    ):
        return _change(
            n, "REVIEW", "supersede_decision", "decisions", active.id, before, after,
            "DECISION_SUPERSEDE", f"Supersedes the decision for `{key}`.", candidate.evidence,
        )  # fmt: skip

    return _change(
        n, "CONFLICT", "update_item_fields", "decisions", active.id, before, after,
        "DECISION_VALUE_CONFLICT", f"Contradicts the active decision `{key}`.", candidate.evidence,
        conflict_kind="decision_value",
    )  # fmt: skip


_TASK_MESSAGES: Final[dict[str, str]] = {
    "TASK_STATUS_ADVANCED": "Status: {old} → {new}.",
    "TASK_DEPRIORITIZED": "Status: {old} → {new} (de-prioritized).",
    "TASK_DROPPED_REVIEW": "Status: {old} → dropped.",
    "TASK_UNBLOCKED_REVIEW": "Status: {old} → {new}.",
    "TASK_STATUS_CONFLICT": (
        "Saved context says this task is done, but the import says it is now {new}, "
        "with no reopen evidence."
    ),
    "TASK_REVIVED": "Status: dropped → {new}.",
    "TASK_REOPENED": "Evidence suggests this task was reopened: “{quote}”.",
}


def _classify_task(
    candidate: Any,
    head_items: list[Any],
    head: ContextContent,
    mc: MergeContext,
    n: int,
    flagged: bool,
) -> ProposedChange:
    """PLAN §9.5's task status transition matrix, the staleness rule, field enrichment, and the
    §9.6.1 failure-repeat precedence rule."""
    after = _candidate_fields("tasks", candidate)
    if flagged:
        return _change(
            n, "QUARANTINE", "add_item", "tasks", None, None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip

    failure = _failure_repeat_match(
        candidate_norm=normalize_for_match(candidate.title),
        decision_key=None, value_norm=None, failed_attempts=head.failed_attempts,
    )  # fmt: skip
    if failure is not None:
        match = _find_head_match("tasks", candidate, head_items)
        target = match.item if match is not None and match.confident else None
        op = "update_item_fields" if target is not None else "add_item"
        return _change(
            n, "CONFLICT", op, "tasks", target.id if target else None,
            existing_item_fields("tasks", target) if target else None, after,
            "FAILURE_REPEAT",
            _repeat_message(failure),
            candidate.evidence, conflict_kind="failure_repeat",
        )  # fmt: skip

    match = _find_head_match("tasks", candidate, head_items)
    if match is None:
        return _change(
            n, "AUTO", "add_item", "tasks", None, None, after,
            "TASKS_NEW", "New task.", candidate.evidence,
        )  # fmt: skip
    if not match.confident:
        return _change(
            n, "REVIEW", "update_item_fields", "tasks", match.item.id,
            existing_item_fields("tasks", match.item), after,
            "POSSIBLE_DUPLICATE", _possible_dup_message(match.item.title), candidate.evidence,
        )  # fmt: skip

    existing = match.item
    before = existing_item_fields("tasks", existing)
    status_changed = candidate.status != existing.status
    # A stale import can't be trusted about status even when it happens to *agree* with the head
    # (PLAN §9.10 Example 2c: an old chat re-affirming the already-current status is still
    # `STALE_IMPORT`, not a plain duplicate) — so this is not gated on `status_changed`.
    stale = (
        mc.conversation_ended_at is not None
        and mc.conversation_ended_at < existing.status_changed_at
    )

    related_union = list(dict.fromkeys([*existing.related_files, *after["related_files"]]))
    enrichment: dict[str, Any] = {}
    if related_union != existing.related_files:
        enrichment["related_files"] = related_union
    description_filled = not existing.description and candidate.description
    description_replaced = bool(existing.description) and bool(candidate.description) and (
        candidate.description != existing.description
    )  # fmt: skip
    if description_filled:
        enrichment["description"] = candidate.description

    effective_status = existing.status if stale else candidate.status
    final_after = {**before, **enrichment, "status": effective_status}
    if effective_status == "blocked":
        final_after["blocked_reason"] = existing.blocked_reason or after.get("blocked_reason")
    else:
        final_after["blocked_reason"] = None

    if stale:
        if enrichment:
            return _change(
                n, "AUTO", "update_item_fields", "tasks", existing.id, before, final_after,
                "TASK_FIELDS_ENRICHED",
                "Status change ignored (the conversation predates the task's last status change); "
                "other fields updated.",
                candidate.evidence,
            )  # fmt: skip
        return _change(
            n, "SKIP", "update_item_fields", "tasks", existing.id, before, final_after,
            "STALE_IMPORT", "This conversation ended before the task's last status change.",
            candidate.evidence,
        )  # fmt: skip

    if not status_changed:
        if description_replaced:
            return _change(
                n, "REVIEW", "update_item_fields", "tasks", existing.id, before, final_after,
                "TASK_DESCRIPTION_CHANGE", "Replaces the current description.", candidate.evidence,
            )  # fmt: skip
        if enrichment:
            return _change(
                n, "AUTO", "update_item_fields", "tasks", existing.id, before, final_after,
                "TASK_FIELDS_ENRICHED", "Fills in missing task details.", candidate.evidence,
            )  # fmt: skip
        return _change(
            n, "SKIP", "update_item_fields", "tasks", existing.id, before, final_after,
            "TASKS_DUPLICATE", "Matches the existing task.", candidate.evidence,
        )  # fmt: skip

    cls, reason = _TASK_TRANSITIONS[(existing.status, candidate.status)]
    conflict_kind: ConflictKind | None = None
    if cls == "CONFLICT":
        if candidate.reopened and _has_reopen_signal(candidate.evidence):
            cls, reason = "REVIEW", "TASK_REOPENED"
        else:
            conflict_kind = "task_status"
    if cls == "AUTO" and description_replaced:
        cls, reason = "REVIEW", "TASK_DESCRIPTION_CHANGE"
        message = "Replaces the current description."
    else:
        message = _TASK_MESSAGES[reason].format(
            old=existing.status, new=candidate.status, quote=candidate.evidence.quote
        )
    return _change(
        n, cls, "update_item_fields", "tasks", existing.id, before, final_after, reason, message,
        candidate.evidence, conflict_kind=conflict_kind,
    )  # fmt: skip


def _classify_bug(
    candidate: Any, head_items: list[Any], mc: MergeContext, n: int, flagged: bool
) -> ProposedChange:
    """PLAN §9.5's bugs row: new -> AUTO, open -> resolved/wontfix -> AUTO, a closed bug reopening
    -> REVIEW `BUG_REGRESSION`, a severity change -> REVIEW, and the staleness rule (using
    `resolved_at`, since bugs have no `status_changed_at`)."""
    after = _candidate_fields("bugs", candidate)
    if flagged:
        return _change(
            n, "QUARANTINE", "add_item", "bugs", None, None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip
    match = _find_head_match("bugs", candidate, head_items)
    if match is None:
        return _change(
            n, "AUTO", "add_item", "bugs", None, None, after,
            "BUGS_NEW", "New bug.", candidate.evidence,
        )  # fmt: skip
    if not match.confident:
        return _change(
            n, "REVIEW", "update_item_fields", "bugs", match.item.id,
            existing_item_fields("bugs", match.item), after,
            "POSSIBLE_DUPLICATE", _possible_dup_message(match.item.title), candidate.evidence,
        )  # fmt: skip

    existing = match.item
    before = existing_item_fields("bugs", existing)
    status_changed = candidate.status != existing.status
    stale = (
        mc.conversation_ended_at is not None
        and existing.resolved_at is not None
        and mc.conversation_ended_at < existing.resolved_at
    )
    severity_changed = candidate.severity != existing.severity
    related_union = list(dict.fromkeys([*existing.related_files, *after["related_files"]]))
    enrichment: dict[str, Any] = {}
    if related_union != existing.related_files:
        enrichment["related_files"] = related_union
    description_filled = not existing.description and candidate.description
    description_replaced = bool(existing.description) and bool(candidate.description) and (
        candidate.description != existing.description
    )  # fmt: skip
    if description_filled:
        enrichment["description"] = candidate.description

    effective_status = existing.status if stale else candidate.status
    final_after = {
        **before,
        **enrichment,
        "status": effective_status,
        "severity": candidate.severity,
    }

    if stale:
        if severity_changed:
            return _change(
                n, "REVIEW", "update_item_fields", "bugs", existing.id, before, final_after,
                "BUG_SEVERITY_CHANGE", f"Severity: {existing.severity} → {candidate.severity}.",
                candidate.evidence,
            )  # fmt: skip
        if enrichment:
            return _change(
                n, "AUTO", "update_item_fields", "bugs", existing.id, before, final_after,
                "BUG_FIELDS_ENRICHED",
                "Status change ignored (stale import); other fields updated.", candidate.evidence,
            )  # fmt: skip
        return _change(
            n, "SKIP", "update_item_fields", "bugs", existing.id, before, final_after,
            "STALE_IMPORT", "This conversation ended before the bug was resolved.",
            candidate.evidence,
        )  # fmt: skip

    if severity_changed:
        return _change(
            n, "REVIEW", "update_item_fields", "bugs", existing.id, before, final_after,
            "BUG_SEVERITY_CHANGE", f"Severity: {existing.severity} → {candidate.severity}.",
            candidate.evidence,
        )  # fmt: skip

    if not status_changed:
        if description_replaced:
            return _change(
                n, "REVIEW", "update_item_fields", "bugs", existing.id, before, final_after,
                "BUG_DESCRIPTION_CHANGE", "Replaces the current description.", candidate.evidence,
            )  # fmt: skip
        if enrichment:
            return _change(
                n, "AUTO", "update_item_fields", "bugs", existing.id, before, final_after,
                "BUG_FIELDS_ENRICHED", "Fills in missing bug details.", candidate.evidence,
            )  # fmt: skip
        return _change(
            n, "SKIP", "update_item_fields", "bugs", existing.id, before, final_after,
            "BUGS_DUPLICATE", "Matches the existing bug.", candidate.evidence,
        )  # fmt: skip

    if existing.status == "open":
        return _change(
            n, "AUTO", "update_item_fields", "bugs", existing.id, before, final_after,
            "BUG_RESOLVED", f"Status: open → {candidate.status}.", candidate.evidence,
        )  # fmt: skip
    if candidate.status == "open":
        return _change(
            n, "REVIEW", "update_item_fields", "bugs", existing.id, before, final_after,
            "BUG_REGRESSION", f"Status: {existing.status} → open (regression).", candidate.evidence,
        )  # fmt: skip
    return _change(
        n, "REVIEW", "update_item_fields", "bugs", existing.id, before, final_after,
        "BUG_STATUS_CHANGE", f"Status: {existing.status} → {candidate.status}.", candidate.evidence,
    )  # fmt: skip


def _classify_tech(
    candidate: Any, head_items: list[Any], head_decisions: list[Any], n: int, flagged: bool
) -> ProposedChange:
    """PLAN §9.5's tech_stack row, including `TECH_CONTRADICTS_DECISION`: a new primary-database
    entry that disagrees with the active `database.primary` decision is REVIEW, not AUTO."""
    after = _candidate_fields("tech_stack", candidate)
    if flagged:
        return _change(
            n, "QUARANTINE", "add_item", "tech_stack", None, None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip
    match = _find_head_match("tech_stack", candidate, head_items)
    if match is None:
        norm_name = normalize_for_match(candidate.name)
        if candidate.category == "database" and norm_name in _PRIMARY_DB_VALUES:
            active_db = next(
                (d for d in head_decisions if d.key == "database.primary" and d.status == "active"),
                None,
            )
            if active_db is not None and active_db.value_norm != norm_name:
                return _change(
                    n, "REVIEW", "add_item", "tech_stack", None, None, after,
                    "TECH_CONTRADICTS_DECISION",
                    f"Contradicts the active decision `database.primary` = {active_db.value_norm}.",
                    candidate.evidence,
                )  # fmt: skip
        return _change(
            n, "AUTO", "add_item", "tech_stack", None, None, after,
            "TECH_STACK_NEW", "New item.", candidate.evidence,
        )  # fmt: skip
    existing = match.item
    before = existing_item_fields("tech_stack", existing)
    version_changed = normalize_for_match(candidate.version or "") != normalize_for_match(
        existing.version or ""
    )
    if version_changed:
        return _change(
            n, "REVIEW", "update_item_fields", "tech_stack", existing.id, before, after,
            "TECH_VERSION_CHANGE",
            f"Version: {existing.version or 'unspecified'} → {candidate.version or 'unspecified'}.",
            candidate.evidence,
        )  # fmt: skip
    return _change(
        n, "SKIP", "update_item_fields", "tech_stack", existing.id, before, after,
        "TECH_STACK_DUPLICATE", "Matches an existing item.", candidate.evidence,
    )  # fmt: skip


def _classify_requirement(
    candidate: Any, head_items: list[Any], n: int, flagged: bool
) -> ProposedChange:
    """PLAN §9.5's requirements row: new -> AUTO, active -> met -> AUTO, -> dropped -> REVIEW
    (removing a requirement always needs a human), a POSSIBLE match -> REVIEW."""
    after = _candidate_fields("requirements", candidate)
    if flagged:
        return _change(
            n, "QUARANTINE", "add_item", "requirements", None, None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip
    match = _find_head_match("requirements", candidate, head_items)
    if match is None:
        return _change(
            n, "AUTO", "add_item", "requirements", None, None, after,
            "REQUIREMENTS_NEW", "New requirement.", candidate.evidence,
        )  # fmt: skip
    if not match.confident:
        return _change(
            n, "REVIEW", "update_item_fields", "requirements", match.item.id,
            existing_item_fields("requirements", match.item), after,
            "POSSIBLE_DUPLICATE", "Possible duplicate; review before applying.", candidate.evidence,
        )  # fmt: skip
    existing = match.item
    before = existing_item_fields("requirements", existing)
    if candidate.status == existing.status:
        return _change(
            n, "SKIP", "update_item_fields", "requirements", existing.id, before, after,
            "REQUIREMENTS_DUPLICATE", "Matches an existing requirement.", candidate.evidence,
        )  # fmt: skip
    if candidate.status == "dropped":
        return _change(
            n, "REVIEW", "update_item_fields", "requirements", existing.id, before, after,
            "REQUIREMENT_DROPPED", "Marks this requirement as dropped.", candidate.evidence,
        )  # fmt: skip
    if existing.status == "active" and candidate.status == "met":
        return _change(
            n, "AUTO", "update_item_fields", "requirements", existing.id, before, after,
            "REQUIREMENT_MET", "Requirement met.", candidate.evidence,
        )  # fmt: skip
    return _change(
        n, "REVIEW", "update_item_fields", "requirements", existing.id, before, after,
        "REQUIREMENT_STATUS_CHANGE", f"Status: {existing.status} → {candidate.status}.",
        candidate.evidence,
    )  # fmt: skip


_ENRICHABLE_TEXT_FIELDS: Final[dict[str, tuple[str, ...]]] = {
    "failed_attempts": ("reason", "recommendation"),
    "important_files": ("purpose",),
}


def _classify_generic(
    section: str, candidate: Any, head_items: list[Any], head: ContextContent, n: int, flagged: bool
) -> ProposedChange:
    """The shared shape for sections whose rule is simply "new -> AUTO, exact duplicate -> SKIP
    (plus AUTO enrichment of any empty fillable field), a POSSIBLE match -> REVIEW, anything else
    that touches an existing item -> REVIEW": current_state, next_actions, preferences,
    constraints, failed_attempts, important_files. (Constraints and the three note-shaped sections
    have no status the extractor can set at all — PLAN §9.5's "→ dropped: REVIEW" for constraints
    describes a *direct-edit* capability, not something an import candidate can trigger.)"""
    if section == "important_files" and not _valid_path(candidate.path):
        return _change(
            n, "SKIP", "add_item", section, None, None, {"path": candidate.path},
            "INVALID_PATH", "Not a valid repository-relative path.", candidate.evidence,
        )  # fmt: skip
    after = _candidate_fields(section, candidate)
    if section == "next_actions":
        _resolve_related_task(after, candidate, head)
    if flagged:
        return _change(
            n, "QUARANTINE", "add_item", section, None, None, after,
            "QUARANTINE_INJECTION", "Flagged by the injection/secret scanner.", candidate.evidence,
        )  # fmt: skip
    match = _find_head_match(section, candidate, head_items)
    if match is None:
        return _change(
            n, "AUTO", "add_item", section, None, None, after,
            f"{section.upper()}_NEW", "New item.", candidate.evidence,
        )  # fmt: skip
    if not match.confident:
        return _change(
            n, "REVIEW", "update_item_fields", section, match.item.id,
            existing_item_fields(section, match.item), after,
            "POSSIBLE_DUPLICATE", "Possible duplicate; review before applying.", candidate.evidence,
        )  # fmt: skip

    existing = match.item
    before = existing_item_fields(section, existing)
    enrichable = _ENRICHABLE_TEXT_FIELDS.get(section, ())
    enrichment = {
        field: after[field]
        for field in enrichable
        if not getattr(existing, field) and after.get(field)
    }
    core_before = {k: v for k, v in before.items() if k not in enrichable}
    core_after = {k: v for k, v in after.items() if k not in enrichable}

    if before == after:
        return _change(
            n, "SKIP", "update_item_fields", section, existing.id, before, after,
            f"{section.upper()}_DUPLICATE", "Matches an existing item.", candidate.evidence,
        )  # fmt: skip
    if core_before == core_after and enrichment:
        final_after = {**before, **enrichment}
        return _change(
            n, "AUTO", "update_item_fields", section, existing.id, before, final_after,
            f"{section.upper()}_ENRICHED", "Fills in missing details.", candidate.evidence,
        )  # fmt: skip
    return _change(
        n, "REVIEW", "update_item_fields", section, existing.id, before, after,
        f"{section.upper()}_TOUCHES_EXISTING", "Touches an existing item; review before applying.",
        candidate.evidence,
    )  # fmt: skip


_GENERIC_SECTIONS: Final = frozenset(
    {
        "current_state",
        "next_actions",
        "preferences",
        "constraints",
        "failed_attempts",
        "important_files",
    }
)


def merge(
    head: ContextContent,
    ext: ExtractionResult,
    mc: MergeContext,
    flagged_refs: frozenset[str] = frozenset(),
) -> list[ProposedChange]:
    """PLAN §9.2: ``merge(head, ext, mc) -> list[ProposedChange]``. Pure and deterministic."""
    reduced = reduce_within_import(ext)
    counter = itertools.count(1)
    changes: list[ProposedChange] = []

    for field in ("goal", "description"):
        candidate = getattr(reduced, field)
        if candidate is not None:
            flagged = field in flagged_refs
            changes.append(_classify_document(field, candidate, head, next(counter), flagged))

    for section in _ITEM_SECTIONS:
        head_items = head.section(section)
        for index, candidate in enumerate(getattr(reduced, section)):
            ref = f"{section}[{index}]"
            flagged = ref in flagged_refs
            n = next(counter)
            if section == "decisions":
                changes.append(_classify_decision(candidate, head_items, head, n, flagged))
            elif section == "tasks":
                changes.append(_classify_task(candidate, head_items, head, mc, n, flagged))
            elif section == "bugs":
                changes.append(_classify_bug(candidate, head_items, mc, n, flagged))
            elif section == "tech_stack":
                changes.append(_classify_tech(candidate, head_items, head.decisions, n, flagged))
            elif section == "requirements":
                changes.append(_classify_requirement(candidate, head_items, n, flagged))
            else:
                assert section in _GENERIC_SECTIONS
                changes.append(_classify_generic(section, candidate, head_items, head, n, flagged))
    return changes


def to_context_op(change: ProposedChange) -> ContextOp:
    """Convert one selected ``ProposedChange`` into the ``ContextOp`` that applies it (§9.8)."""
    if change.op == "set_document":
        return SetDocument(field=change.section, value=change.after)  # type: ignore[arg-type]
    if change.op == "add_item":
        return AddItem(section=change.section, fields=change.after)  # type: ignore[arg-type]
    if change.op == "update_item_fields":
        if change.target_id is None:  # pragma: no cover - every classifier sets it for this op
            raise ValueError("update_item_fields change has no target_id")
        return UpdateItemFields(section=change.section, id=change.target_id, fields=change.after)  # type: ignore[arg-type]
    if change.op == "supersede_decision":
        if change.target_id is None:  # pragma: no cover - _classify_decision always sets it
            raise ValueError("supersede_decision change has no target_id")
        return SupersedeDecision(old_id=change.target_id, new_fields=change.after)
    raise ValueError(change.op)  # pragma: no cover - ChangeOp has only these four values


def op_from_entity(entity_type: str, entity_id: str | None, fields: dict[str, Any]) -> ContextOp:
    """Build the ``ContextOp`` that sets one entity's fields directly — used to accept or
    customize a conflict's incoming value (§9.9), where there is no ``ProposedChange`` any more,
    just the `conflicts` row's ``entity_type``/``entity_id``/``incoming_value``."""
    if entity_type in ("goal", "description"):
        return SetDocument(field=entity_type, value=fields)  # type: ignore[arg-type]
    if entity_id is not None:
        return UpdateItemFields(section=entity_type, id=entity_id, fields=fields)  # type: ignore[arg-type]
    return AddItem(section=entity_type, fields=fields)  # type: ignore[arg-type]
