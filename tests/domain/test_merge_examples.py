"""PLAN §9.10's worked examples, as golden tests (Phase 11 acceptance criterion 1): every row of
Examples 1, 2, and 3 must produce exactly the stated class and reason code.
"""

from datetime import UTC, datetime, timedelta

from contextbridge_core.domain.merge import MergeContext, merge
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.extraction import (
    CandidateDecision,
    CandidateFailure,
    CandidateTask,
    CandidateTech,
    Evidence,
    EvidencePosition,
    ExtractionResult,
)
from contextbridge_core.schema.ops import AddItem, SetItemStatus

T14 = datetime(2026, 9, 13, 14, 0, tzinfo=UTC)


def ev(order: int = 1, quote: str = "evidence") -> Evidence:
    return Evidence(quote=quote, position=EvidencePosition(chunk=0, order=order))


def apply_at(
    content: ContextContent, ops: list[object], version: int, now: datetime
) -> ContextContent:
    ctx = OpContext(version=version, now=now, source_kind="manual")
    return apply_ops(content, ops, ctx)  # type: ignore[arg-type]


# ------------------------------------------------------------------ Example 1: Postgres vs Mongo


def _head_v4() -> ContextContent:
    content = apply_at(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={
                    "key": "database.primary",
                    "decision": "Use PostgreSQL",
                    "value_norm": "postgresql",
                    "reason": "Concurrent transaction processing",
                },
            )
        ],
        version=2,
        now=T14,
    )
    return content


def test_1a_plain_contradiction_is_conflict() -> None:
    head = _head_v4()
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="database.primary", subject="database",
                decision="Let's store transactions in MongoDB, the schema is flexible.",
                value="MongoDB", change_type="new", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "CONFLICT"
    assert change.reason_code == "DECISION_VALUE_CONFLICT"
    assert change.conflict_kind == "decision_value"
    (active,) = head.decisions
    assert change.target_id == active.id


def test_1b_explicit_switch_is_review_supersede() -> None:
    head = _head_v4()
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="database.primary", subject="database",
                decision="We're switching from PostgreSQL to MongoDB for document storage.",
                value="MongoDB", change_type="change", previous_value="PostgreSQL", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "REVIEW"
    assert change.reason_code == "DECISION_SUPERSEDE"
    assert change.op == "supersede_decision"


def test_1c_same_thing_different_words_is_skip() -> None:
    head = _head_v4()
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="database.primary", subject="database", decision="Use Postgres 16.",
                value="Postgres 16", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "SKIP"
    assert change.reason_code == "DECISION_DUPLICATE"


def test_1d_different_key_is_auto_add() -> None:
    head = _head_v4()
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="database.document_store", subject="datastore",
                decision="Add MongoDB for storing raw webhook payloads.",
                value="MongoDB", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "AUTO"
    assert change.reason_code == "DECISION_NEW"


def test_1e_tech_stack_contradicts_the_decision_is_review() -> None:
    head = _head_v4()
    ext = ExtractionResult(
        tech_stack=[CandidateTech(name="MongoDB", category="database", evidence=ev())]
    )
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "REVIEW"
    assert change.reason_code == "TECH_CONTRADICTS_DECISION"


# ------------------------------------------------------------------ Example 2: task status


def _head_with_abc() -> ContextContent:
    content = ContextContent()
    content = apply_at(
        content,
        [
            AddItem(section="tasks", fields={"title": "Task A", "status": "pending"}),
            AddItem(section="tasks", fields={"title": "Task B", "status": "pending"}),
            AddItem(
                section="tasks",
                fields={"title": "Implement WebSocket alerts", "status": "pending"},
            ),
        ],
        version=2, now=T14 - timedelta(hours=2),
    )  # fmt: skip
    task_a, task_b, task_c = content.tasks
    content = apply_at(
        content,
        [
            SetItemStatus(section="tasks", id=task_a.id, status="done", extra={}),
            SetItemStatus(section="tasks", id=task_b.id, status="done", extra={}),
            SetItemStatus(section="tasks", id=task_c.id, status="active", extra={}),
        ],
        version=3, now=T14,
    )  # fmt: skip
    return content


def test_2a_normal_progress_is_auto() -> None:
    head = _head_with_abc()
    (task_c,) = [t for t in head.tasks if t.title == "Implement WebSocket alerts"]
    ext = ExtractionResult(
        tasks=[
            CandidateTask(
                title="Implement WebSocket alerts", status="done", evidence=ev(1, "C is finished")
            ),
            CandidateTask(title="Starting D", status="active", evidence=ev(2, "Starting D")),
        ]
    )  # fmt: skip
    changes = merge(head, ext, MergeContext())
    c_change = next(c for c in changes if c.target_id == task_c.id)
    d_change = next(c for c in changes if c.target_id is None)
    assert c_change.cls == "AUTO" and c_change.after["status"] == "done"
    assert d_change.cls == "AUTO" and d_change.reason_code == "TASKS_NEW"


def test_2c_stale_import_is_skip_even_when_status_agrees() -> None:
    """The old chat ended before C's last status change, so its claim is stale — even though it
    happens to still say "active", matching the current status."""
    head = _head_with_abc()
    ext = ExtractionResult(
        tasks=[
            CandidateTask(
                title="Implement WebSocket alerts",
                status="active",
                evidence=ev(1, "C is in progress"),
            )
        ]
    )
    mc = MergeContext(conversation_ended_at=T14 - timedelta(hours=1))
    (change,) = merge(head, ext, mc)
    assert change.cls == "SKIP"
    assert change.reason_code == "STALE_IMPORT"


def test_2d_contradiction_without_evidence_is_conflict() -> None:
    head = _head_with_abc()
    (task_a,) = [t for t in head.tasks if t.title == "Task A"]  # already done
    ext = ExtractionResult(
        tasks=[CandidateTask(title="Task A", status="active", evidence=ev(1, "A is active"))]
    )
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "CONFLICT"
    assert change.reason_code == "TASK_STATUS_CONFLICT"
    assert change.conflict_kind == "task_status"
    assert change.target_id == task_a.id


def test_2e_real_reopen_is_review() -> None:
    head = _head_with_abc()
    ext = ExtractionResult(
        tasks=[
            CandidateTask(
                title="Task A", status="active", reopened=True,
                evidence=ev(1, "Task A regressed, the reconnect test is still failing, reopening"),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "REVIEW"
    assert change.reason_code == "TASK_REOPENED"


def test_2f_possible_duplicate_is_review() -> None:
    head = _head_with_abc()
    ext = ExtractionResult(
        tasks=[
            CandidateTask(
                title="Real-time alerts via WebSocket", status="pending",
                evidence=ev(1, "possible duplicate phrasing"),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "REVIEW"
    assert change.reason_code == "POSSIBLE_DUPLICATE"


# ------------------------------------------------------------------ Example 3: failure memory


def _head_with_failure() -> ContextContent:
    return apply_at(
        ContextContent(),
        [
            AddItem(
                section="failed_attempts",
                fields={
                    "attempt": "Poll /alerts every 5 seconds",
                    "outcome": "rejected",
                    "reason": "high latency and wasted requests during idle periods",
                    "do_not_repeat": True,
                    "related_decision_key": "realtime.transport",
                },
            )
        ],
        version=2, now=T14,
    )  # fmt: skip


def test_3_structural_match_on_decision_is_conflict() -> None:
    head = _head_with_failure()
    ext = ExtractionResult(
        decisions=[
            CandidateDecision(
                key="realtime.transport", subject="realtime", decision="Use polling",
                value="polling", evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "CONFLICT"
    assert change.reason_code == "FAILURE_REPEAT"
    assert change.conflict_kind == "failure_repeat"


def test_3_lexical_match_on_task_is_conflict() -> None:
    head = _head_with_failure()
    ext = ExtractionResult(
        tasks=[
            CandidateTask(
                title="Poll alerts endpoint every 3 seconds", status="pending", evidence=ev()
            )
        ]
    )
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "CONFLICT"
    assert change.reason_code == "FAILURE_REPEAT"
    assert change.conflict_kind == "failure_repeat"


def test_failed_attempts_are_always_additive() -> None:
    """PLAN §9.5: a *new*, unrelated failed attempt is always AUTO — failure memory only ever
    grows."""
    head = _head_with_failure()
    ext = ExtractionResult(
        failed_attempts=[
            CandidateFailure(
                attempt="Use a single global lock for all writes", outcome="abandoned",
                evidence=ev(),
            )
        ]
    )  # fmt: skip
    (change,) = merge(head, ext, MergeContext())
    assert change.cls == "AUTO"
    assert change.reason_code == "FAILED_ATTEMPTS_NEW"
