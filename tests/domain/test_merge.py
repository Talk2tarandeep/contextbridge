"""``domain.merge`` (PLAN §9.2-9.4, and the MVP-1 classifier, PLAN §19 Phase 6)."""

from datetime import UTC, datetime

from contextbridge_core.domain.merge import MergeContext, merge, to_context_op
from contextbridge_core.domain.merge.aliases import infer_decision_key, normalize_for_match
from contextbridge_core.domain.merge.engine import reduce_within_import
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.extraction import (
    CandidateDecision,
    CandidateFile,
    CandidateTask,
    CandidateText,
    Evidence,
    EvidencePosition,
    ExtractionResult,
)
from contextbridge_core.schema.ops import AddItem, SetDocument, UpdateItemFields

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
MC = MergeContext()


def ev(order: int = 1, quote: str = "evidence") -> Evidence:
    return Evidence(quote=quote, position=EvidencePosition(chunk=0, order=order))


def head_with(*ops: object) -> ContextContent:
    ctx = OpContext(version=2, now=NOW, source_kind="manual")
    return apply_ops(ContextContent(), list(ops), ctx)  # type: ignore[arg-type]


# ------------------------------------------------------------------ aliases


def test_normalize_for_match_applies_aliases_and_strips_version() -> None:
    assert normalize_for_match("Postgres 16") == "postgresql"
    assert normalize_for_match("PostgreSQL") == "postgresql"
    assert normalize_for_match("pg") == "postgresql"


def test_infer_decision_key_uses_subject_alias_then_falls_back_to_custom() -> None:
    assert infer_decision_key("explicit.key", "anything") == "explicit.key"
    assert infer_decision_key(None, "database") == "database.primary"
    assert infer_decision_key(None, "some totally new subject") == "custom.some_totally_new_subject"


# ------------------------------------------------------------------ within-import reduction


def test_reduce_within_import_collapses_duplicate_tasks_last_wins() -> None:
    ext = ExtractionResult(
        tasks=[
            CandidateTask(
                title="Implement JWT auth", status="active", related_files=["a.py"], evidence=ev(1)
            ),
            CandidateTask(
                title="Implement JWT Auth", status="done", related_files=["b.py"], evidence=ev(2)
            ),
        ]
    )
    reduced = reduce_within_import(ext)
    (task,) = reduced.tasks
    assert task.status == "done"  # later evidence order wins
    assert set(task.related_files) == {"a.py", "b.py"}  # unioned


def test_reduce_within_import_leaves_distinct_items_alone() -> None:
    ext = ExtractionResult(
        tasks=[
            CandidateTask(title="Implement JWT auth", status="active", evidence=ev(1)),
            CandidateTask(title="Write the billing report", status="pending", evidence=ev(2)),
        ]
    )
    assert len(reduce_within_import(ext).tasks) == 2


# ------------------------------------------------------------------ merge: new vs touches-existing


def _existing_task(title: str, status: str = "active") -> AddItem:
    return AddItem(section="tasks", fields={"title": title, "status": status})


def _existing_decision(key: str, decision: str, value_norm: str) -> AddItem:
    return AddItem(
        section="decisions", fields={"key": key, "decision": decision, "value_norm": value_norm}
    )


def test_new_task_against_an_empty_head_is_auto() -> None:
    ext = ExtractionResult(
        tasks=[CandidateTask(title="Set up CI", status="pending", evidence=ev())]
    )
    (change,) = merge(ContextContent(), ext, MC)
    assert change.cls == "AUTO"
    assert change.op == "add_item"
    assert change.target_id is None


def test_task_forward_progress_on_a_matched_title_is_auto() -> None:
    """PLAN §9.5's task transition matrix: active -> done is a forward move, not "touches
    existing = REVIEW" (that MVP-1 catch-all is gone as of Phase 11)."""
    head = head_with(_existing_task("Implement JWT auth"))
    (existing,) = head.tasks
    ext = ExtractionResult(
        tasks=[CandidateTask(title="Implement JWT auth", status="done", evidence=ev())]
    )
    (change,) = merge(head, ext, MC)
    assert change.cls == "AUTO"
    assert change.reason_code == "TASK_STATUS_ADVANCED"
    assert change.op == "update_item_fields"
    assert change.target_id == existing.id
    assert change.after["status"] == "done"


def test_task_deprioritized_on_a_matched_title_is_review() -> None:
    head = head_with(_existing_task("Implement JWT auth", status="active"))
    (existing,) = head.tasks
    ext = ExtractionResult(
        tasks=[CandidateTask(title="Implement JWT auth", status="pending", evidence=ev())]
    )
    (change,) = merge(head, ext, MC)
    assert change.cls == "REVIEW"
    assert change.reason_code == "TASK_DEPRIORITIZED"
    assert change.target_id == existing.id


def test_exact_duplicate_task_is_skip() -> None:
    head = head_with(_existing_task("Implement JWT auth"))
    ext = ExtractionResult(
        tasks=[CandidateTask(title="Implement JWT auth", status="active", evidence=ev())]
    )
    (change,) = merge(head, ext, MC)
    assert change.cls == "SKIP"


def test_decision_same_key_same_value_is_skip() -> None:
    head = head_with(_existing_decision("database.primary", "Use PostgreSQL", "postgresql"))
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="database.primary", subject="database", decision="Use PostgreSQL 16",
                value="Postgres 16", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MC)
    assert change.cls == "SKIP"  # "Postgres 16" normalizes to the same value as "postgresql"


def test_decision_same_key_different_value_is_conflict() -> None:
    """PLAN §9.5 / §9.10 Example 1a: an unexplained value change is never applied silently."""
    head = head_with(_existing_decision("database.primary", "Use PostgreSQL", "postgresql"))
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="database.primary", subject="database", decision="Use MongoDB",
                value="MongoDB", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MC)
    assert change.cls == "CONFLICT"
    assert change.conflict_kind == "decision_value"
    assert change.after["value_norm"] == "mongodb"


def test_goal_is_auto_when_head_is_empty_and_conflict_when_it_differs() -> None:
    ext = ExtractionResult(goal=CandidateText(text="Ship the MVP", evidence=ev()))
    (auto_change,) = merge(ContextContent(), ext, MC)
    assert auto_change.cls == "AUTO" and auto_change.op == "set_document"

    different = {"text": "Ship something completely different"}
    head = head_with(SetDocument(field="goal", value=different))
    (conflict_change,) = merge(head, ext, MC)
    assert conflict_change.cls == "CONFLICT"
    assert conflict_change.conflict_kind == "goal"


def test_invalid_important_file_path_is_skip() -> None:
    ext = ExtractionResult(
        important_files=[CandidateFile(path="/etc/passwd", purpose="nope", evidence=ev())]
    )
    (change,) = merge(ContextContent(), ext, MC)
    assert change.cls == "SKIP"
    assert change.reason_code == "INVALID_PATH"


def test_flagged_candidates_are_always_quarantined() -> None:
    ext = ExtractionResult(tasks=[CandidateTask(title="Anything", status="pending", evidence=ev())])
    (change,) = merge(ContextContent(), ext, MC, frozenset({"tasks[0]"}))
    assert change.cls == "QUARANTINE"


# ------------------------------------------------------------------ to_context_op


def test_to_context_op_maps_each_op_shape() -> None:
    ext = ExtractionResult(
        goal=CandidateText(text="Ship it", evidence=ev()),
        tasks=[CandidateTask(title="Set up CI", status="pending", evidence=ev())],
    )
    changes = merge(ContextContent(), ext, MC)
    ops = {type(to_context_op(c)) for c in changes}
    assert ops == {SetDocument, AddItem}

    head = head_with(AddItem(section="tasks", fields={"title": "Set up CI", "status": "pending"}))
    (existing,) = head.tasks
    ext2 = ExtractionResult(tasks=[CandidateTask(title="Set up CI", status="done", evidence=ev())])
    (review,) = merge(head, ext2, MC)
    op = to_context_op(review)
    assert isinstance(op, UpdateItemFields)
    assert op.id == existing.id
