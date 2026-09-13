"""``apply_ops`` (PLAN §10.1, §10.2 step 5)."""

from datetime import UTC, datetime

import pytest

from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.ops import (
    AddItem,
    ArchiveItem,
    SetDocument,
    SetItemStatus,
    SetPriority,
    SupersedeDecision,
    UnarchiveItem,
    UpdateItemFields,
)

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def ctx(version: int = 1, **overrides: object) -> OpContext:
    defaults: dict[str, object] = {"version": version, "now": NOW, "source_kind": "manual"}
    return OpContext(**(defaults | overrides))  # type: ignore[arg-type]


def code_of(error: pytest.ExceptionInfo[ContextBridgeError]) -> ErrorCode:
    return error.value.code


# ------------------------------------------------------------------ AddItem


def test_add_item_computes_id_provenance_and_priority() -> None:
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "Implement JWT auth", "status": "active"})],
        ctx(),
    )
    (task,) = content.tasks
    assert task.id.startswith("task_")
    assert task.priority == "critical"  # active -> critical (§8)
    assert task.priority_locked is False
    assert task.provenance.created_in_version == task.provenance.updated_in_version == 1
    assert task.provenance.created_at == NOW
    assert task.status_changed_at == NOW  # defaulted


def test_add_item_rejects_protected_fields() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            ContextContent(),
            [
                AddItem(
                    section="tasks", fields={"title": "x", "status": "pending", "id": "task_forged"}
                )
            ],
            ctx(),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


def test_add_item_reports_a_missing_required_field() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(ContextContent(), [AddItem(section="tasks", fields={"status": "pending"})], ctx())
    assert code_of(error) is ErrorCode.VALIDATION_ERROR
    assert "title" in error.value.message


def test_add_blocked_task_needs_a_reason() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            ContextContent(),
            [AddItem(section="tasks", fields={"title": "x", "status": "blocked"})],
            ctx(),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR
    assert "blocked_reason" in error.value.message


def test_add_done_task_gets_completed_at() -> None:
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "x", "status": "done"})],
        ctx(),
    )
    assert content.tasks[0].completed_at == NOW


def test_add_decision_derives_value_norm_when_missing() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={"key": "database.primary", "decision": "Use PostgreSQL"},
            )
        ],
        ctx(),
    )
    assert content.decisions[0].value_norm == "use postgresql"
    assert content.decisions[0].decided_at == NOW


def test_add_note_defaults_status_to_active() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="requirements",
                fields={"text": "Must support offline use", "category": "functional"},
            )
        ],
        ctx(),
    )
    assert content.requirements[0].status == "active"


def test_add_to_an_invalid_section_is_rejected() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            ContextContent(), [AddItem(section="tasks", fields={})], ctx()
        )  # missing title etc anyway
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


def test_two_active_decisions_with_the_same_key_are_rejected() -> None:
    """The cross-item invariant (I2) is checked once, when the whole content is reconstructed."""
    ops = [
        AddItem(
            section="decisions", fields={"key": "database.primary", "decision": "Use PostgreSQL"}
        ),
        AddItem(section="decisions", fields={"key": "database.primary", "decision": "Use MongoDB"}),
    ]
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(ContextContent(), ops, ctx())
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


# ------------------------------------------------------------------ UpdateItemFields


def test_update_item_fields_partial_merge_and_touches_provenance() -> None:
    added = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "Old title", "status": "pending"})],
        ctx(version=1),
    )
    task_id = added.tasks[0].id
    later = NOW.replace(hour=13)
    updated = apply_ops(
        added,
        [UpdateItemFields(section="tasks", id=task_id, fields={"description": "more detail"})],
        ctx(version=2, now=later),
    )
    task = updated.tasks[0]
    assert task.title == "Old title"  # untouched fields survive
    assert task.description == "more detail"
    assert task.provenance.created_in_version == 1
    assert task.provenance.updated_in_version == 2
    assert task.provenance.updated_at == later


def test_update_unknown_item_is_not_found() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            ContextContent(),
            [UpdateItemFields(section="tasks", id="task_" + "0" * 26, fields={"title": "x"})],
            ctx(),
        )
    assert code_of(error) is ErrorCode.NOT_FOUND


# ------------------------------------------------------------------ SetItemStatus


def test_set_item_status_task_transitions() -> None:
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "x", "status": "pending"})],
        ctx(version=1),
    )
    task_id = content.tasks[0].id
    content = apply_ops(
        content, [SetItemStatus(section="tasks", id=task_id, status="active")], ctx(version=2)
    )
    assert content.tasks[0].status == "active"
    assert content.tasks[0].priority == "critical"

    content = apply_ops(
        content,
        [SetItemStatus(section="tasks", id=task_id, status="done")],
        ctx(version=3, now=NOW.replace(hour=14)),
    )
    task = content.tasks[0]
    assert task.status == "done"
    assert task.completed_at == NOW.replace(hour=14)
    assert task.priority == "low"


def test_set_item_status_rejects_sections_without_a_status_field() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="failed_attempts",
                fields={"attempt": "poll every 5s", "outcome": "rejected"},
            )
        ],
        ctx(),
    )
    failure_id = content.failed_attempts[0].id
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            content,
            [SetItemStatus(section="failed_attempts", id=failure_id, status="anything")],
            ctx(version=2),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


# ------------------------------------------------------------------ ArchiveItem / UnarchiveItem


def test_archive_then_unarchive_round_trips_the_item() -> None:
    added = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "Keep me", "status": "pending"})],
        ctx(version=1),
    )
    task = added.tasks[0]

    archived = apply_ops(added, [ArchiveItem(section="tasks", id=task.id)], ctx(version=2))
    assert archived.tasks == []

    restored_fields = task.model_dump(mode="python")
    restored = apply_ops(
        archived,
        [UnarchiveItem(section="tasks", id=task.id, fields=restored_fields)],
        ctx(version=3),
    )
    assert restored.tasks[0].id == task.id
    assert restored.tasks[0].title == "Keep me"
    assert restored.tasks[0].provenance.created_in_version == 1  # history is preserved
    assert restored.tasks[0].provenance.updated_in_version == 3  # restoring is itself a touch


def test_archive_unknown_item_is_not_found() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(ContextContent(), [ArchiveItem(section="tasks", id="task_" + "0" * 26)], ctx())
    assert code_of(error) is ErrorCode.NOT_FOUND


def test_unarchive_an_id_already_present_is_rejected() -> None:
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "x", "status": "pending"})],
        ctx(),
    )
    task = content.tasks[0]
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            content,
            [UnarchiveItem(section="tasks", id=task.id, fields=task.model_dump(mode="python"))],
            ctx(version=2),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


# ------------------------------------------------------------------ SetDocument


def test_set_document_goal_and_description() -> None:
    content = apply_ops(
        ContextContent(),
        [
            SetDocument(field="goal", value={"text": "Ship SentinelPay v1"}),
            SetDocument(field="description", value={"text": "A payments demo project."}),
        ],
        ctx(),
    )
    assert content.project.goal.text == "Ship SentinelPay v1"
    assert content.project.goal.provenance is not None
    assert content.project.description.text == "A payments demo project."


def test_set_document_architecture_and_environment() -> None:
    content = apply_ops(
        ContextContent(),
        [
            SetDocument(
                field="architecture", value={"summary": "A FastAPI backend.", "components": []}
            ),
            SetDocument(
                field="environment", value={"services": ["postgres"], "env_var_names": ["CB_MODE"]}
            ),
        ],
        ctx(),
    )
    assert content.architecture.summary == "A FastAPI backend."
    assert content.environment.services == ["postgres"]


def test_set_document_rejects_a_forged_provenance() -> None:
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            ContextContent(),
            [
                SetDocument(
                    field="goal", value={"text": "x", "provenance": {"created_in_version": 999}}
                )
            ],
            ctx(),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


# ------------------------------------------------------------------ SupersedeDecision


def test_supersede_decision_keeps_the_link_and_the_key() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={"key": "database.primary", "decision": "Use PostgreSQL"},
            )
        ],
        ctx(version=1),
    )
    old_id = content.decisions[0].id
    content = apply_ops(
        content,
        [
            SupersedeDecision(
                old_id=old_id, new_fields={"decision": "Use MongoDB", "value_norm": "mongodb"}
            )
        ],
        ctx(version=2),
    )
    old = next(d for d in content.decisions if d.id == old_id)
    new = next(d for d in content.decisions if d.id != old_id)
    assert old.status == "superseded"
    assert old.superseded_by == new.id
    assert new.status == "active"
    assert new.supersedes == old_id
    assert new.key == "database.primary"  # the key is reused, not supplied
    assert old.priority == "low"
    assert new.priority == "high"


def test_supersede_a_non_active_decision_is_rejected() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={"key": "database.primary", "decision": "Use PostgreSQL"},
            )
        ],
        ctx(version=1),
    )
    old_id = content.decisions[0].id
    content = apply_ops(
        content,
        [
            SupersedeDecision(
                old_id=old_id, new_fields={"decision": "Use MongoDB", "value_norm": "mongodb"}
            )
        ],
        ctx(version=2),
    )
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            content,
            [
                SupersedeDecision(
                    old_id=old_id, new_fields={"decision": "Use SQLite", "value_norm": "sqlite"}
                )
            ],
            ctx(version=3),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


def test_supersede_with_a_different_key_is_rejected() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={"key": "database.primary", "decision": "Use PostgreSQL"},
            )
        ],
        ctx(version=1),
    )
    old_id = content.decisions[0].id
    with pytest.raises(ContextBridgeError) as error:
        apply_ops(
            content,
            [
                SupersedeDecision(
                    old_id=old_id,
                    new_fields={
                        "key": "database.cache",
                        "decision": "Use Redis",
                        "value_norm": "redis",
                    },
                )
            ],
            ctx(version=2),
        )
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


# ------------------------------------------------------------------ SetPriority


def test_set_priority_locks_the_item_against_recompute() -> None:
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": "x", "status": "done"})],  # floor would be "low"
        ctx(version=1),
    )
    task_id = content.tasks[0].id
    content = apply_ops(
        content,
        [SetPriority(section="tasks", id=task_id, priority="critical", lock=True)],
        ctx(version=2),
    )
    assert content.tasks[0].priority == "critical"
    assert content.tasks[0].priority_locked is True

    # A further, unrelated commit does not recompute the locked item back down to "low".
    content = apply_ops(
        content,
        [AddItem(section="tasks", fields={"title": "y", "status": "pending"})],
        ctx(version=3),
    )
    locked = next(task for task in content.tasks if task.id == task_id)
    assert locked.priority == "critical"


# ------------------------------------------------------------------ priority hints (acceptance 5)


def test_priority_hint_is_capped_at_high_even_when_critical() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="tech_stack",
                fields={"name": "Redis", "category": "database"},
                priority_hint="critical",
            )
        ],
        ctx(),
    )
    # tech_stack's floor is always "medium" (§8); the hint pushes it up, but only to "high".
    assert content.tech_stack[0].priority == "high"


def test_priority_hint_does_not_survive_the_next_commit() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="tech_stack",
                fields={"name": "Redis", "category": "database"},
                priority_hint="critical",
            )
        ],
        ctx(version=1),
    )
    content = apply_ops(
        content,
        [AddItem(section="tech_stack", fields={"name": "Postgres", "category": "database"})],
        ctx(version=2),
    )
    redis = next(item for item in content.tech_stack if item.name == "Redis")
    assert redis.priority == "medium"  # the hint from v1 is gone; only the floor remains
