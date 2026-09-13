"""ExtractionResult: what the LLM (or the heuristic parser) must return (PLAN §7.6, §25 AM8).

Candidates carry no IDs; the merge step assigns them. Text is lenient (sanitized and truncated,
ADR-013), and paths and env-var names stay raw strings that the merge step validates and SKIPs
if invalid. There is deliberately no delete operation: information can only leave the active
view through status changes that need at least REVIEW.
"""

from typing import Literal

from pydantic import Field, NonNegativeInt

from contextbridge_core.schema.primitives import (
    CandidateModel,
    CandText40,
    CandText64,
    CandText80,
    CandText200,
    CandText280,
    CandText500,
    CandText1000,
    CandText1024,
    CandText2000,
    CandText4000,
    Priority,
    TaskStatus,
)


class EvidencePosition(CandidateModel):
    chunk: NonNegativeInt
    order: NonNegativeInt


class Evidence(CandidateModel):
    quote: CandText280
    position: EvidencePosition


class CandidateText(CandidateModel):
    text: CandText2000
    evidence: Evidence


class CandidateComponent(CandidateModel):
    name: CandText80
    description: CandText1000
    files: list[CandText1024] = Field(default_factory=list, max_length=30)
    evidence: Evidence


class CandidateRuntime(CandidateModel):
    name: CandText40
    version: CandText40


class CandidateEnvironment(CandidateModel):
    runtimes: list[CandidateRuntime] = Field(default_factory=list, max_length=20)
    services: list[CandText80] = Field(default_factory=list, max_length=30)
    env_var_names: list[CandText64] = Field(default_factory=list, max_length=100)


class CandidateTech(CandidateModel):
    name: CandText80
    category: Literal[
        "language",
        "framework",
        "database",
        "infrastructure",
        "library",
        "tool",
        "service",
        "other",
    ]
    version: CandText40 | None = None
    evidence: Evidence


class CandidateRequirement(CandidateModel):
    text: CandText1000
    category: Literal["functional", "non_functional"] | None = None
    status: Literal["active", "met", "dropped"] = "active"
    evidence: Evidence


class CandidateConstraint(CandidateModel):
    text: CandText1000
    category: Literal["security", "performance", "compliance", "technical", "business", "other"]
    evidence: Evidence


class CandidateNote(CandidateModel):
    """Used for current_state and preferences."""

    text: CandText1000
    evidence: Evidence


class CandidateNextAction(CandidateModel):
    text: CandText1000
    related_task_title: CandText200 | None = None
    evidence: Evidence


class CandidateTask(CandidateModel):
    title: CandText200
    description: CandText4000 | None = None
    status: TaskStatus
    blocked_reason: CandText500 | None = None
    related_files: list[CandText1024] = Field(default_factory=list, max_length=50)
    reopened: bool = False
    evidence: Evidence


class CandidateDecision(CandidateModel):
    key: CandText64 | None = None
    subject: CandText200
    decision: CandText500
    value: CandText200
    reason: CandText2000 | None = None
    alternatives: list[CandText200] = Field(default_factory=list, max_length=10)
    change_type: Literal["new", "reaffirm", "change", "revert"] = "new"
    previous_value: CandText200 | None = None
    evidence: Evidence


class CandidateFailure(CandidateModel):
    attempt: CandText500
    outcome: Literal["rejected", "failed", "abandoned"]
    reason: CandText2000 | None = None
    recommendation: CandText500 | None = None
    related_decision_key: CandText64 | None = None
    evidence: Evidence


class CandidateBug(CandidateModel):
    title: CandText200
    description: CandText4000 | None = None
    severity: Literal["critical", "high", "medium", "low"]
    status: Literal["open", "resolved", "wontfix"] = "open"
    related_files: list[CandText1024] = Field(default_factory=list, max_length=50)
    evidence: Evidence


class CandidateFile(CandidateModel):
    path: CandText1024
    purpose: CandText500 | None = None
    evidence: Evidence


class PriorityHint(CandidateModel):
    """A suggested priority for a candidate, e.g. ref='tasks[2]'. Capped at 'high' by merge (§8)."""

    ref: CandText80
    priority: Priority


class ExtractionResult(CandidateModel):
    schema_version: Literal["1.0"] = "1.0"
    goal: CandidateText | None = None
    description: CandidateText | None = None
    architecture_summary: CandidateText | None = None
    architecture_components: list[CandidateComponent] = Field(default_factory=list, max_length=50)
    environment: CandidateEnvironment = Field(default_factory=CandidateEnvironment)
    tech_stack: list[CandidateTech] = Field(default_factory=list, max_length=100)
    requirements: list[CandidateRequirement] = Field(default_factory=list, max_length=300)
    constraints: list[CandidateConstraint] = Field(default_factory=list, max_length=200)
    current_state: list[CandidateNote] = Field(default_factory=list, max_length=100)
    next_actions: list[CandidateNextAction] = Field(default_factory=list, max_length=50)
    preferences: list[CandidateNote] = Field(default_factory=list, max_length=50)
    tasks: list[CandidateTask] = Field(default_factory=list, max_length=500)
    decisions: list[CandidateDecision] = Field(default_factory=list, max_length=300)
    failed_attempts: list[CandidateFailure] = Field(default_factory=list, max_length=300)
    bugs: list[CandidateBug] = Field(default_factory=list, max_length=300)
    important_files: list[CandidateFile] = Field(default_factory=list, max_length=500)
    priority_hints: list[PriorityHint] = Field(default_factory=list, max_length=500)

    def candidate_count(self) -> int:
        singles = sum(
            value is not None for value in (self.goal, self.description, self.architecture_summary)
        )
        lists = (
            self.architecture_components,
            self.tech_stack,
            self.requirements,
            self.constraints,
            self.current_state,
            self.next_actions,
            self.preferences,
            self.tasks,
            self.decisions,
            self.failed_attempts,
            self.bugs,
            self.important_files,
        )
        return singles + sum(len(values) for values in lists)
