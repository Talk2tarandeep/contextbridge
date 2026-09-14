"""``domain.agent_changes`` (PLAN §15.5): typed MCP ``update_context`` changes turned into an
``ExtractionResult`` the ordinary §9 ``merge`` classifier can read.
"""

from datetime import UTC, datetime

from contextbridge_core.domain.agent_changes import agent_changes_to_extraction
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.mcp import (
    AddBug,
    AddDecision,
    AddFailedAttempt,
    AddFile,
    AddNextAction,
    AddNote,
    AddTask,
    SetBugStatus,
    SetTaskStatus,
)
from contextbridge_core.schema.ops import AddItem

NOW = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)


def ctx(version: int) -> OpContext:
    return OpContext(version=version, now=NOW, source_kind="manual")


def test_add_task_becomes_a_candidate_task_with_synthetic_evidence() -> None:
    extraction = agent_changes_to_extraction(
        [AddTask(title="Implement billing", status="active")], head=ContextContent()
    )
    (task,) = extraction.tasks
    assert task.title == "Implement billing"
    assert task.status == "active"
    assert task.evidence.position.order == 0


def test_set_task_status_carries_the_reopened_flag() -> None:
    extraction = agent_changes_to_extraction(
        [SetTaskStatus(task_title="Ship it", status="active", reopened=True)],
        head=ContextContent(),
    )
    (task,) = extraction.tasks
    assert task.status == "active"
    assert task.reopened is True


def test_set_bug_status_reuses_the_existing_bugs_severity() -> None:
    content = apply_ops(
        ContextContent(),
        [AddItem(section="bugs", fields={"title": "Login crashes", "severity": "critical"})],
        ctx(2),
    )
    extraction = agent_changes_to_extraction(
        [SetBugStatus(bug_title="Login crashes", status="resolved")], head=content
    )
    (bug,) = extraction.bugs
    assert bug.severity == "critical"  # not overwritten by a guessed default
    assert bug.status == "resolved"


def test_set_bug_status_falls_back_to_a_safe_default_when_no_existing_bug_matches() -> None:
    extraction = agent_changes_to_extraction(
        [SetBugStatus(bug_title="Unknown bug", status="resolved")], head=ContextContent()
    )
    (bug,) = extraction.bugs
    assert bug.severity == "medium"


def test_add_bug_keeps_its_own_declared_severity() -> None:
    extraction = agent_changes_to_extraction(
        [AddBug(title="New bug", severity="high")], head=ContextContent()
    )
    (bug,) = extraction.bugs
    assert bug.severity == "high"
    assert bug.status == "open"


def test_changes_are_routed_to_the_right_sections() -> None:
    extraction = agent_changes_to_extraction(
        [
            AddDecision(subject="DB", decision="Use Postgres", value="postgres"),
            AddFailedAttempt(attempt="Polling", outcome="rejected"),
            AddNextAction(text="Write tests"),
            AddNote(section="current_state", text="Auth is done"),
            AddNote(section="requirements", text="Must support SSO", category="functional"),
            AddFile(path="apps/api/main.py", purpose="entrypoint"),
        ],
        head=ContextContent(),
    )
    assert len(extraction.decisions) == 1
    assert len(extraction.failed_attempts) == 1
    assert len(extraction.next_actions) == 1
    assert len(extraction.current_state) == 1
    assert len(extraction.requirements) == 1
    assert len(extraction.important_files) == 1
