"""Wire types for the MCP ``update_context`` tool (PLAN §15.5).

An agent calling ``update_context`` supplies typed facts, not raw chat text: there is no LLM
extraction stage to run. ``domain.agent_changes`` turns a list of these into an ``ExtractionResult``
that the ordinary §9 ``merge`` classifier can then classify exactly as it would a chat-derived
candidate — same AUTO/REVIEW/CONFLICT/SKIP/QUARANTINE rules, same staleness and duplicate checks,
same review workflow for anything that isn't a clean addition. An agent therefore cannot overwrite
a decision, reopen a done task, or drop a constraint on its own (PLAN §15.4).

Every change matches an existing item by the same human-readable key a chat extraction would use
(a task's title, a bug's title, a decision's key) rather than by internal id, because that id is
never given to a tool that has no ``get_item_id``-shaped read.
"""

from typing import Annotated, Literal

from pydantic import Field

from contextbridge_core.schema.primitives import (
    CBModel,
    DecisionKey,
    ItemId,
    RelPath,
    TaskStatus,
    Text200,
    Text500,
    Text1000,
    Text2000,
    Text4000,
)


class AddTask(CBModel):
    change: Literal["add_task"] = "add_task"
    title: Text200
    description: Text4000 | None = None
    status: TaskStatus = "pending"
    blocked_reason: Text500 | None = None
    related_files: list[RelPath] = Field(default_factory=list, max_length=50)


class SetTaskStatus(CBModel):
    change: Literal["set_task_status"] = "set_task_status"
    task_title: Text200
    status: TaskStatus
    blocked_reason: Text500 | None = None
    # Explicit re-open signal (PLAN §9.5/§9.6): a done task moving to pending/active/blocked
    # without this set to true classifies as CONFLICT, not REVIEW, and never auto-applies.
    reopened: bool = False


class AddDecision(CBModel):
    change: Literal["add_decision"] = "add_decision"
    key: DecisionKey | None = None
    subject: Text200
    decision: Text500
    value: Text200
    reason: Text2000 | None = None
    alternatives: list[Text200] = Field(default_factory=list, max_length=10)
    change_type: Literal["new", "reaffirm", "change", "revert"] = "new"
    previous_value: Text200 | None = None


class AddFailedAttempt(CBModel):
    change: Literal["add_failed_attempt"] = "add_failed_attempt"
    attempt: Text500
    outcome: Literal["rejected", "failed", "abandoned"]
    reason: Text2000 | None = None
    recommendation: Text500 | None = None
    related_decision_key: DecisionKey | None = None


class AddBug(CBModel):
    change: Literal["add_bug"] = "add_bug"
    title: Text200
    description: Text4000 | None = None
    severity: Literal["critical", "high", "medium", "low"]
    related_files: list[RelPath] = Field(default_factory=list, max_length=50)


class SetBugStatus(CBModel):
    change: Literal["set_bug_status"] = "set_bug_status"
    bug_title: Text200
    status: Literal["open", "resolved", "wontfix"]


class AddNextAction(CBModel):
    change: Literal["add_next_action"] = "add_next_action"
    text: Text1000
    related_task_title: Text200 | None = None


class AddNote(CBModel):
    """Requirements, constraints, current-state notes, and preferences share this shape
    (CLAUDE.md's ``NotesSection`` precedent); ``section`` picks which one."""

    change: Literal["add_note"] = "add_note"
    section: Literal["requirements", "constraints", "current_state", "preferences"]
    text: Text1000
    category: Literal["functional", "non_functional"] | None = None  # requirements only


class AddFile(CBModel):
    change: Literal["add_file"] = "add_file"
    path: RelPath
    purpose: Text500 | None = None


AgentChange = Annotated[
    AddTask
    | SetTaskStatus
    | AddDecision
    | AddFailedAttempt
    | AddBug
    | SetBugStatus
    | AddNextAction
    | AddNote
    | AddFile,
    Field(discriminator="change"),
]


class AgentUpdateRequest(CBModel):
    base_version: int = Field(ge=1)
    changes: list[AgentChange] = Field(min_length=1, max_length=50)
    session_id: ItemId | None = None


class AgentUpdateResult(CBModel):
    """Same shape for ``update_context`` and ``save_context`` (PLAN §15.5)."""

    proposal_id: ItemId
    auto_applied: int = Field(ge=0)
    pending_review: int = Field(ge=0)
    conflicts: int = Field(ge=0)
    new_version: int | None = Field(default=None, ge=1)
