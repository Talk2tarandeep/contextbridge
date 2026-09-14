"""``merge``: the pure function that turns one import into a list of ``ProposedChange``s
(PLAN §9.2). Same inputs, same output, always — no I/O, no clock, no randomness.

**MVP-1 classification** (PLAN §19 Phase 6 Build note): only four classes are produced.

- A candidate with no match in the head is **AUTO** (new).
- A candidate that matches an existing item, and isn't an exact duplicate of it, is **REVIEW**:
  "touches an existing item", so a human decides. This collapses several distinct full-§9.5
  outcomes (supersede, reopen, field enrichment, ...) into one conservative "review before
  applying" bucket — never wrong to ask a human, just less specific than Phase 11's rules will be.
- An exact duplicate is **SKIP**.
- Anything ``domain.candidate_scan`` flagged is **QUARANTINE**, overriding the above.

``CONFLICT`` and the rest of §9.5's exhaustive table (staleness, task-status transitions, decision
supersede/revert, ...) arrive in Phase 11. Only ``goal``/``description`` (documents) and the eleven
``ContextContent`` item sections are merged; see ``domain.merge.candidates`` for why
``architecture``/``environment`` are not yet included.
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
from contextbridge_core.schema.ops import AddItem, ContextOp, SetDocument, UpdateItemFields
from contextbridge_core.schema.primitives import AgentKind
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


@dataclass(frozen=True)
class MergeContext:
    """PLAN §9.2. ``conversation_ended_at``/``agent`` are carried for the staleness and evidence
    rules that arrive with the full §9.5 table in Phase 11; MVP-1's classifier does not use them."""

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


def _find_head_match(section: str, candidate: Any, head_items: list[Any]) -> Any | None:
    key = _norm_key_for_candidate(section, candidate)
    if section in _EXACT_SECTIONS:
        for item in head_items:
            if _norm_key_for_stored(section, item) == key:
                return item
        return None
    threshold, floor = FUZZY_THRESHOLDS.get(section, (88, None))
    cutoff = floor if floor is not None else threshold
    best: Any = None
    best_score: float = -1.0
    for item in head_items:
        score = fuzz.token_set_ratio(key, _norm_key_for_stored(section, item))
        if score > best_score:
            best, best_score = item, score
    return best if best is not None and best_score >= cutoff else None


def _is_duplicate(section: str, candidate: Any, head_item: Any) -> bool:
    """Whether ``candidate`` would change anything about the matched head item. A near-identical
    *title* is what makes two tasks "the same task" (``_find_head_match``); it says nothing about
    whether the incoming status, description, or other fields differ, which is what actually
    decides SKIP (nothing to do) vs. REVIEW (touches existing) here."""
    if section == "decisions":
        return bool(normalize_for_match(candidate.value) == head_item.value_norm)
    if section == "important_files":
        return bool((candidate.purpose or None) == (head_item.purpose or None))
    if section == "tech_stack":
        return normalize_for_match(candidate.version or "") == normalize_for_match(
            head_item.version or ""
        )
    return _candidate_fields(section, candidate) == _existing_fields(section, head_item)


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


def _existing_fields(section: str, item: Any) -> dict[str, Any]:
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
        conflict_kind=None,
        fingerprint=_fingerprint(section, target_id, after),
    )


def _classify_document(
    field: str, candidate: Any, head: ContextContent, n: int, flagged: bool
) -> ProposedChange:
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
    return _change(
        n, "REVIEW", "set_document", field, None, before, after,
        f"{field.upper()}_CHANGE", f"Replaces the current {field}.", candidate.evidence,
    )  # fmt: skip


def _classify_item(
    section: str, candidate: Any, head_items: list[Any], head: ContextContent, n: int, flagged: bool
) -> ProposedChange:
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
    before = _existing_fields(section, match)
    if _is_duplicate(section, candidate, match):
        return _change(
            n, "SKIP", "update_item_fields", section, match.id, before, after,
            f"{section.upper()}_DUPLICATE", "Matches an existing item.", candidate.evidence,
        )  # fmt: skip
    return _change(
        n, "REVIEW", "update_item_fields", section, match.id, before, after,
        f"{section.upper()}_TOUCHES_EXISTING", "Touches an existing item; review before applying.",
        candidate.evidence,
    )  # fmt: skip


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
            if section == "important_files" and not _valid_path(candidate.path):
                changes.append(
                    _change(
                        next(counter), "SKIP", "add_item", section, None, None,
                        {"path": candidate.path}, "INVALID_PATH",
                        "Not a valid repository-relative path.", candidate.evidence,
                    )
                )  # fmt: skip
                continue
            flagged = ref in flagged_refs
            changes.append(
                _classify_item(section, candidate, head_items, head, next(counter), flagged)
            )
    return changes


def to_context_op(change: ProposedChange) -> ContextOp:
    """Convert one selected ``ProposedChange`` into the ``ContextOp`` that applies it (§9.8)."""
    if change.op == "set_document":
        return SetDocument(field=change.section, value=change.after)  # type: ignore[arg-type]
    if change.op == "add_item":
        return AddItem(section=change.section, fields=change.after)  # type: ignore[arg-type]
    if change.op == "update_item_fields":
        if change.target_id is None:  # pragma: no cover - engine.py always sets it for this op
            raise ValueError("update_item_fields change has no target_id")
        return UpdateItemFields(section=change.section, id=change.target_id, fields=change.after)  # type: ignore[arg-type]
    raise ValueError(change.op)  # pragma: no cover - ChangeOp has only these three values
