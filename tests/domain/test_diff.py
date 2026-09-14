"""``domain.diff`` (PLAN §10.3, §10.4): the full field-level diff and the ops that drive restore.

Property tests use ``hypothesis`` to walk random task-op sequences from an empty content (the same
"grow a random but always-valid content" approach ``tests/db/test_context_engine_property.py`` uses
for I1, adapted here to drive two related contents ``a`` and ``b`` instead of one).
"""

from datetime import UTC, datetime
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from contextbridge_core.domain.diff import diff, ops_from_diff, summarize_changes
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent
from contextbridge_core.schema.ops import (
    AddItem,
    ArchiveItem,
    SetDocument,
    SetItemStatus,
    UpdateItemFields,
)

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
STATUSES = ("pending", "active", "blocked", "done", "dropped")


def ctx(version: int) -> OpContext:
    return OpContext(version=version, now=NOW, source_kind="manual")


# ------------------------------------------------------------------ unit tests


def _add_task(
    content: ContextContent, version: int, title: str, status: str = "pending"
) -> ContextContent:
    op = AddItem(section="tasks", fields={"title": title, "status": status})
    return apply_ops(content, [op], ctx(version))


def _add_postgres_decision(content: ContextContent, version: int) -> ContextContent:
    fields = {
        "key": "database.primary", "decision": "Use PostgreSQL", "value_norm": "postgresql",
    }  # fmt: skip
    op = AddItem(section="decisions", fields=fields)
    return apply_ops(content, [op], ctx(version))


def test_diff_reports_added_items() -> None:
    a = ContextContent()
    b = _add_task(a, 2, "Set up CI")
    result = diff(a, b)
    (task_id,) = [task.id for task in b.tasks]
    assert result.sections["tasks"].added == [task_id]
    assert result.sections["tasks"].removed == []
    assert result.sections["tasks"].modified == []
    assert result.sections["decisions"].is_empty()


def test_diff_reports_a_status_change_separately_from_other_fields() -> None:
    a = _add_task(ContextContent(), 2, "Set up CI", status="active")
    (task_id,) = [task.id for task in a.tasks]
    b = apply_ops(a, [SetItemStatus(section="tasks", id=task_id, status="done")], ctx(3))
    result = diff(a, b)
    (item_diff,) = result.sections["tasks"].modified
    assert item_diff.status_change == ("active", "done")
    assert not any(change.field == "status" for change in item_diff.changed_fields)


def test_diff_ignores_provenance_and_decision_derived_fields() -> None:
    a = _add_postgres_decision(ContextContent(), 2)
    (dec_id,) = [d.id for d in a.decisions]
    # A no-op re-save (same decision text) still touches provenance internally, but `apply_ops`'s
    # own `_revert_untouched_provenance` reverts that — so exercise the ignored-fields path more
    # directly: a change to `reason` only, which must show up, while `value_norm`/`provenance`
    # must not appear among the reported changed fields even though `apply_ops` updates them.
    b = apply_ops(
        a,
        [UpdateItemFields(section="decisions", id=dec_id, fields={"reason": "Needs ACID"})],
        ctx(3),
    )
    (item_diff,) = diff(a, b).sections["decisions"].modified
    fields = {change.field for change in item_diff.changed_fields}
    assert fields == {"reason"}


def test_diff_reports_document_status_set_modified_cleared() -> None:
    a = ContextContent()
    b = apply_ops(a, [SetDocument(field="goal", value={"text": "Ship it"})], ctx(2))
    c = apply_ops(b, [SetDocument(field="goal", value={"text": "Ship it faster"})], ctx(3))
    d = apply_ops(c, [SetDocument(field="goal", value={"text": ""})], ctx(4))

    assert diff(a, b).documents["goal"].status == "set"
    assert diff(b, c).documents["goal"].status == "modified"
    assert diff(c, d).documents["goal"].status == "cleared"
    assert diff(a, a).documents["goal"].status == "unchanged"


def test_diff_is_a_net_change_between_any_two_versions() -> None:
    """An item added and removed between a and c does not appear in diff(a, c) (PLAN §10.3)."""
    a = ContextContent()
    b = _add_task(a, 2, "Temporary task")
    (task_id,) = [task.id for task in b.tasks]
    c = apply_ops(b, [ArchiveItem(section="tasks", id=task_id)], ctx(3))
    assert diff(a, c).sections["tasks"].is_empty()


def test_ops_from_diff_only_touches_what_actually_changed() -> None:
    """An unrelated, untouched item gets no op at all (this is what makes restore able to
    reproduce an old version's exact content hash for pure-addition histories)."""
    a = _add_task(ContextContent(), 2, "Untouched task", status="active")
    b = _add_task(a, 3, "New task")
    ops = ops_from_diff(b, a)  # b -> a: only "New task" should be archived
    assert len(ops) == 1
    assert isinstance(ops[0], ArchiveItem)


def test_summarize_changes_still_ignores_decision_derived_fields() -> None:
    """Phase 5's counter-only summary shares the same ignore rules as the new full diff."""
    a = _add_postgres_decision(ContextContent(), 2)
    (dec_id,) = [d.id for d in a.decisions]
    b = apply_ops(
        a,
        [UpdateItemFields(section="decisions", id=dec_id, fields={"decision": "Use PostgreSQL"})],
        ctx(3),
    )
    assert summarize_changes(a, b)["sections"] == {}


# ------------------------------------------------------------------ property tests (hypothesis)


def _random_task_walk(
    content: ContextContent, data: st.DataObject, steps: int, version_start: int
) -> ContextContent:
    version = version_start
    for _ in range(steps):
        live_ids = [task.id for task in content.tasks]
        choices = ["add"] if not live_ids else ["add", "status", "archive"]
        action = data.draw(st.sampled_from(choices))
        if action == "add":
            status = data.draw(st.sampled_from(STATUSES))
            fields: dict[str, Any] = {"title": f"Task {version}", "status": status}
            if status == "blocked":
                fields["blocked_reason"] = "waiting on something"
            op = AddItem(section="tasks", fields=fields)
        elif action == "archive":
            op = ArchiveItem(section="tasks", id=data.draw(st.sampled_from(live_ids)))
        else:
            status = data.draw(st.sampled_from(STATUSES))
            extra = {"blocked_reason": "waiting on something"} if status == "blocked" else {}
            item_id = data.draw(st.sampled_from(live_ids))
            op = SetItemStatus(section="tasks", id=item_id, status=status, extra=extra)
        content = apply_ops(content, [op], ctx(version))
        version += 1
    return content


def _public_content(content: ContextContent) -> dict[str, Any]:
    """Strip provenance and priority: they are expected to differ after a restore commits new
    metadata, even when every observable fact is back to matching the target version exactly."""
    dump = content.model_dump(mode="json")
    for section in ITEM_SECTIONS:
        dump[section] = [
            {
                k: v
                for k, v in item.items()
                if k not in ("provenance", "priority", "priority_locked")
            }
            for item in dump[section]
        ]
    for key in ("goal", "description"):
        dump["project"][key] = {k: v for k, v in dump["project"][key].items() if k != "provenance"}
    dump["architecture"] = {k: v for k, v in dump["architecture"].items() if k != "provenance"}
    dump["environment"] = {k: v for k, v in dump["environment"].items() if k != "provenance"}
    return dump


@given(data=st.data(), steps=st.integers(min_value=0, max_value=8))
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_diff_of_a_content_with_itself_is_empty(data: st.DataObject, steps: int) -> None:
    a = _random_task_walk(ContextContent(), data, steps, version_start=2)
    assert diff(a, a).is_empty()


@given(
    data=st.data(),
    steps_a=st.integers(min_value=0, max_value=6),
    steps_b=st.integers(min_value=0, max_value=6),
)
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_diff_mirrors_with_added_and_removed_swapped(
    data: st.DataObject, steps_a: int, steps_b: int
) -> None:
    a = _random_task_walk(ContextContent(), data, steps_a, version_start=2)
    b = _random_task_walk(a, data, steps_b, version_start=2 + steps_a)

    forward, backward = diff(a, b).sections["tasks"], diff(b, a).sections["tasks"]
    assert sorted(forward.added) == sorted(backward.removed)
    assert sorted(forward.removed) == sorted(backward.added)
    assert {item.id for item in forward.modified} == {item.id for item in backward.modified}


@given(
    data=st.data(),
    steps_a=st.integers(min_value=0, max_value=6),
    steps_b=st.integers(min_value=0, max_value=6),
)
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_apply_ops_from_diff_reproduces_the_target_content(
    data: st.DataObject, steps_a: int, steps_b: int
) -> None:
    """PLAN §10.3: ``apply_ops(a, ops_from_diff(a, b)) == b`` — the invariant restore relies on,
    verified here as observable-content equality (provenance/priority legitimately differ, since
    the ops commit as a brand-new version, not a time machine)."""
    a = _random_task_walk(ContextContent(), data, steps_a, version_start=2)
    b = _random_task_walk(a, data, steps_b, version_start=2 + steps_a)

    ops = ops_from_diff(a, b)
    result = apply_ops(a, ops, ctx(2 + steps_a + steps_b + 1)) if ops else a
    assert _public_content(result) == _public_content(b)
