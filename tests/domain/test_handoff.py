"""``domain.handoff`` (PLAN §12.2-12.5): validation, selection, and the five target renderers."""

import re
from datetime import UTC, datetime

from contextbridge_core.domain.handoff import (
    _FRAMING,
    included_item_ids,
    mandatory_item_ids,
    render,
    select_for_budget,
    validate,
)
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.domain.tokens import estimate_tokens
from contextbridge_core.ids import new_id
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.live import ConflictSummary, GitFinding, GitStateSummary
from contextbridge_core.schema.ops import AddItem, SetDocument

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
TARGETS = ("claude", "chatgpt", "gemini", "cursor", "generic")
_ID_MARKER = re.compile(r'(?:<!-- (\w+_\w+) -->|id="(\w+_\w+)")')


def ctx(version: int) -> OpContext:
    return OpContext(version=version, now=NOW, source_kind="manual")


def _ids_in(text: str) -> set[str]:
    return {a or b for a, b in _ID_MARKER.findall(text)}


def _sentinelpay_content() -> ContextContent:
    content = ContextContent()
    content = apply_ops(
        content, [SetDocument(field="goal", value={"text": "Ship a secure MVP."})], ctx(2)
    )
    content = apply_ops(
        content,
        [
            AddItem(
                section="decisions",
                fields={"key": "database.primary", "decision": "Use PostgreSQL", "reason": "ACID"},
            ),
            AddItem(section="tasks", fields={"title": "Implement JWT auth", "status": "active"}),
            AddItem(section="next_actions", fields={"text": "Write integration tests"}),
            AddItem(
                section="failed_attempts",
                fields={"attempt": "Polling every 5s", "outcome": "rejected", "reason": "too slow"},
            ),
            AddItem(section="bugs", fields={"title": "Login crashes", "severity": "high"}),
        ],
        ctx(3),
    )
    return content


def test_render_produces_the_same_item_ids_for_every_target() -> None:
    content = _sentinelpay_content()
    id_sets = [
        _ids_in(
            render(target, version=3, project_name="SentinelPay", generated_at=NOW, content=content)
        )
        for target in TARGETS
    ]
    assert all(ids == id_sets[0] for ids in id_sets)
    assert id_sets[0] == set(included_item_ids(content))


def test_every_renderer_includes_the_data_framing() -> None:
    content = _sentinelpay_content()
    for target in TARGETS:
        text = render(
            target, version=3, project_name="SentinelPay", generated_at=NOW, content=content
        )
        assert _FRAMING in text or _FRAMING.replace("\n", " ") in text.replace("\n", " ")


def test_claude_renders_xml_sections() -> None:
    content = _sentinelpay_content()
    text = render(
        "claude", version=3, project_name="SentinelPay", generated_at=NOW, content=content
    )
    assert text.startswith("<contextbridge_data")
    assert "<tasks>" in text and "</tasks>" in text
    assert "<framing>" in text


def test_gemini_orders_tasks_before_decisions() -> None:
    content = _sentinelpay_content()
    text = render(
        "gemini", version=3, project_name="SentinelPay", generated_at=NOW, content=content
    )
    assert text.index("### Tasks") < text.index("### Decisions")


def test_cursor_orders_important_files_first() -> None:
    content = apply_ops(
        _sentinelpay_content(),
        [
            AddItem(
                section="important_files",
                fields={"path": "apps/api/main.py", "purpose": "entrypoint"},
            )
        ],
        ctx(4),
    )
    text = render(
        "cursor", version=4, project_name="SentinelPay", generated_at=NOW, content=content
    )
    assert text.index("### Important Files") < text.index("### Tasks")


def test_render_redacts_secrets_planted_via_a_direct_edit() -> None:
    from tests.helpers import fake_secret

    secret = fake_secret("anthropic_key")
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": f"Rotate key {secret}", "status": "active"})],
        ctx(2),
    )
    for target in TARGETS:
        text = render(target, version=2, project_name="P", generated_at=NOW, content=content)
        assert secret not in text
        assert "REDACTED" in text


def test_mandatory_items_are_critical_priority_or_do_not_repeat() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="tasks", fields={"title": "Active task", "status": "active"}
            ),  # critical floor
            AddItem(
                section="tasks", fields={"title": "Pending task", "status": "pending"}
            ),  # medium floor
            AddItem(
                section="failed_attempts",
                fields={"attempt": "Bad idea", "outcome": "rejected", "do_not_repeat": True},
            ),
        ],
        ctx(2),
    )
    active_task = next(t for t in content.tasks if t.status == "active")
    pending_task = next(t for t in content.tasks if t.status == "pending")
    (failure,) = content.failed_attempts

    mandatory = mandatory_item_ids(content)
    assert active_task.id in mandatory
    assert failure.id in mandatory
    assert pending_task.id not in mandatory


# ------------------------------------------------------------------ validate


def test_validate_warns_on_an_empty_project() -> None:
    result = validate(
        ContextContent(), pending_proposals=0, session_count=0, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW,
    )  # fmt: skip
    assert result.ok  # no blocking check yet
    assert result.has_warnings
    failed_ids = {c.id for c in result.checks if not c.passed}
    assert {"GOAL_PRESENT", "CURRENT_TASK_PRESENT", "NEXT_ACTION_PRESENT"} <= failed_ids


def test_validate_passes_cleanly_on_a_well_formed_project() -> None:
    content = _sentinelpay_content()
    content = apply_ops(content, [SetDocument(field="goal", value={"text": "Ship it"})], ctx(4))
    result = validate(
        content, pending_proposals=0, session_count=5, budget_tokens=None,
        target="claude", version=3, project_name="P", generated_at=NOW,
    )  # fmt: skip
    assert result.ok
    assert not result.has_warnings


def test_validate_reports_pending_proposals() -> None:
    result = validate(
        ContextContent(), pending_proposals=2, session_count=0, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW,
    )  # fmt: skip
    check = next(c for c in result.checks if c.id == "NO_PENDING_PROPOSALS")
    assert not check.passed
    assert "2" in check.message


def test_validate_blocks_when_the_budget_cannot_fit_mandatory_items() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="tasks",
                fields={"title": "Active task that is mandatory", "status": "active"},
            )
        ],
        ctx(2),
    )
    result = validate(
        content, pending_proposals=0, session_count=5, budget_tokens=1,
        target="claude", version=2, project_name="P", generated_at=NOW,
    )  # fmt: skip
    assert not result.ok
    check = next(c for c in result.checks if c.id == "BUDGET_FITS_MANDATORY")
    assert check.severity == "blocking" and not check.passed
    assert result.minimum_budget_tokens is not None and result.minimum_budget_tokens > 1


def test_validate_does_not_check_budget_when_none_given() -> None:
    result = validate(
        ContextContent(), pending_proposals=0, session_count=5, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW,
    )  # fmt: skip
    assert all(c.id != "BUDGET_FITS_MANDATORY" for c in result.checks)
    assert result.minimum_budget_tokens is None


def test_validate_reports_open_conflicts() -> None:
    conflict = ConflictSummary(
        id=new_id("cfl"),
        kind="decision_value",
        entity_type="decisions",
        entity_key="database.primary",
        existing_value={"value_norm": "postgresql"},
        incoming_value={"value_norm": "mongodb"},
        detected_at_version=2,
    )
    result = validate(
        ContextContent(), pending_proposals=0, session_count=5, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW, open_conflicts=[conflict],
    )  # fmt: skip
    check = next(c for c in result.checks if c.id == "NO_UNRESOLVED_CONFLICTS")
    assert not check.passed
    assert "1" in check.message
    assert result.has_warnings


def test_validate_skips_git_checks_when_no_repo_is_linked() -> None:
    result = validate(
        ContextContent(), pending_proposals=0, session_count=5, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW, repo_linked=False,
    )  # fmt: skip
    assert all(c.id not in ("GIT_SYNCED", "GIT_FINDINGS") for c in result.checks)


def test_validate_warns_when_a_linked_repo_has_never_been_synced() -> None:
    result = validate(
        ContextContent(), pending_proposals=0, session_count=5, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW, repo_linked=True, git=None,
    )  # fmt: skip
    check = next(c for c in result.checks if c.id == "GIT_SYNCED")
    assert not check.passed
    assert all(c.id != "GIT_FINDINGS" for c in result.checks)  # nothing to evaluate yet


def test_validate_reports_git_warning_findings() -> None:
    git = GitStateSummary(
        snapshot_id=new_id("gsn"),
        taken_at=NOW,
        origin="server",
        findings=[
            GitFinding(code="BRANCH_CHANGED", severity="warning", message="Branch changed."),
        ],
    )
    result = validate(
        ContextContent(), pending_proposals=0, session_count=5, budget_tokens=None,
        target="claude", version=1, project_name="P", generated_at=NOW, repo_linked=True, git=git,
    )  # fmt: skip
    synced = next(c for c in result.checks if c.id == "GIT_SYNCED")
    assert synced.passed
    findings_check = next(c for c in result.checks if c.id == "GIT_FINDINGS")
    assert not findings_check.passed
    assert "Branch changed." in findings_check.message


# ------------------------------------------------------------------ select_for_budget (PLAN §12.4)


def _content_with_many_pending_tasks(n: int) -> ContextContent:
    content = ContextContent()
    ops = [
        AddItem(section="tasks", fields={"title": "The mandatory active task", "status": "active"})
    ]
    ops += [
        AddItem(
            section="tasks",
            fields={
                "title": f"Pending task number {i} with a moderately long descriptive title",
                "status": "pending",
            },
        )
        for i in range(n)
    ]
    ops.append(
        AddItem(
            section="failed_attempts",
            fields={"attempt": "A bad idea", "outcome": "rejected", "do_not_repeat": True},
        )
    )
    return apply_ops(content, ops, ctx(2))


def test_select_for_budget_keeps_mandatory_items_and_counts_omissions() -> None:
    content = _content_with_many_pending_tasks(80)
    active_task = next(task for task in content.tasks if task.status == "active")
    (failure,) = content.failed_attempts

    selected, omitted = select_for_budget(
        content, budget_tokens=500, target="claude", version=2, project_name="P",
        generated_at=NOW, open_conflicts=(), git=None,
    )  # fmt: skip

    included_ids = {item.id for item in selected.iter_items()}
    assert active_task.id in included_ids
    assert failure.id in included_ids
    assert omitted.get("tasks", 0) > 0
    # every included non-mandatory pending task plus the two mandatory items should be present
    assert len(selected.tasks) < len(content.tasks)

    rendered = render(
        "claude", version=2, project_name="P", generated_at=NOW, content=selected, omitted=omitted
    )
    assert estimate_tokens(rendered) <= 500 * 1.05


def test_budgets_of_2k_4k_8k_always_fit_with_mandatory_items_present() -> None:
    content = _content_with_many_pending_tasks(400)
    active_task = next(task for task in content.tasks if task.status == "active")
    (failure,) = content.failed_attempts

    for budget in (2000, 4000, 8000):
        selected, omitted = select_for_budget(
            content, budget_tokens=budget, target="claude", version=2, project_name="P",
            generated_at=NOW, open_conflicts=(), git=None,
        )  # fmt: skip
        included_ids = {item.id for item in selected.iter_items()}
        assert active_task.id in included_ids
        assert failure.id in included_ids

        rendered = render(
            "claude",
            version=2,
            project_name="P",
            generated_at=NOW,
            content=selected,
            omitted=omitted,
        )
        assert estimate_tokens(rendered) <= budget * 1.05


def test_omitted_items_are_never_double_counted_against_the_mandatory_set() -> None:
    content = _content_with_many_pending_tasks(10)
    selected, omitted = select_for_budget(
        content, budget_tokens=1, target="claude", version=2, project_name="P",
        generated_at=NOW, open_conflicts=(), git=None,
    )  # fmt: skip
    # a budget of 1 token still can't drop mandatory items, but every pending task is omitted.
    assert omitted["tasks"] == 10
    assert len(selected.tasks) == 1  # only the mandatory active task survives
