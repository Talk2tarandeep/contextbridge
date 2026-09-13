"""Context items: the typed facts that make up project knowledge (PLAN §7.2-7.3)."""

from typing import ClassVar, Literal, Self

from pydantic import Field, field_validator, model_validator

from contextbridge_core.schema.primitives import (
    AgentKind,
    CBModel,
    DecisionKey,
    ItemId,
    Priority,
    RelPath,
    SourceKind,
    TaskStatus,
    Text40,
    Text80,
    Text200,
    Text280,
    Text300,
    Text500,
    Text1000,
    Text2000,
    Text4000,
    UTCDateTime,
    expect_prefix,
    sorted_unique,
)


class Provenance(CBModel):
    """Where a fact came from and when it changed."""

    created_in_version: int = Field(ge=1)
    updated_in_version: int = Field(ge=1)
    source_kind: SourceKind
    session_id: ItemId | None = None
    agent: AgentKind | None = None
    evidence: Text280 | None = None
    created_at: UTCDateTime
    updated_at: UTCDateTime

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.updated_in_version < self.created_in_version:
            raise ValueError("updated_in_version must be >= created_in_version")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be earlier than created_at")
        expect_prefix(self.session_id, "ses", "session_id")
        return self


class ItemBase(CBModel):
    """Fields shared by every context item."""

    ID_PREFIX: ClassVar[str]

    id: ItemId
    priority: Priority
    priority_locked: bool = False
    provenance: Provenance

    @field_validator("id")
    @classmethod
    def _check_id_prefix(cls, value: str) -> str:
        expected = f"{cls.ID_PREFIX}_"
        if not value.startswith(expected):
            raise ValueError(f"{cls.__name__} id must start with '{expected}'")
        return value


class Task(ItemBase):
    ID_PREFIX: ClassVar[str] = "task"

    title: Text200
    description: Text4000 | None = None
    status: TaskStatus
    blocked_reason: Text500 | None = None
    status_changed_at: UTCDateTime
    completed_at: UTCDateTime | None = None
    related_files: list[RelPath] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _check_status_fields(self) -> Self:
        if (self.status == "done") != (self.completed_at is not None):
            raise ValueError("completed_at must be set if and only if status is 'done'")
        if (self.status == "blocked") != (self.blocked_reason is not None):
            raise ValueError("blocked_reason must be set if and only if status is 'blocked'")
        self.related_files = sorted_unique(self.related_files)
        return self


class Decision(ItemBase):
    ID_PREFIX: ClassVar[str] = "dec"

    key: DecisionKey
    decision: Text500
    value_norm: Text200
    reason: Text2000 | None = None
    alternatives: list[Text200] = Field(default_factory=list, max_length=10)
    status: Literal["active", "superseded", "reverted"]
    supersedes: ItemId | None = None
    superseded_by: ItemId | None = None  # derived by ContextContent; validated for consistency
    decided_at: UTCDateTime

    @model_validator(mode="after")
    def _check_links(self) -> Self:
        if self.value_norm != self.value_norm.casefold():
            raise ValueError("value_norm must be normalized (lowercase)")
        expect_prefix(self.supersedes, "dec", "supersedes")
        expect_prefix(self.superseded_by, "dec", "superseded_by")
        if self.supersedes == self.id:
            raise ValueError("a decision cannot supersede itself")
        return self


class FailedAttempt(ItemBase):
    ID_PREFIX: ClassVar[str] = "fail"

    attempt: Text500
    outcome: Literal["rejected", "failed", "abandoned"]
    reason: Text2000 | None = None
    recommendation: Text500 | None = None
    do_not_repeat: bool = True
    related_task_id: ItemId | None = None
    related_decision_key: DecisionKey | None = None
    attempted_at: UTCDateTime | None = None

    @model_validator(mode="after")
    def _check_refs(self) -> Self:
        expect_prefix(self.related_task_id, "task", "related_task_id")
        return self


class Bug(ItemBase):
    ID_PREFIX: ClassVar[str] = "bug"

    title: Text200
    description: Text4000 | None = None
    severity: Literal["critical", "high", "medium", "low"]
    status: Literal["open", "resolved", "wontfix"]
    reproduction: Text2000 | None = None
    related_files: list[RelPath] = Field(default_factory=list, max_length=50)
    resolved_at: UTCDateTime | None = None

    @model_validator(mode="after")
    def _check_status_fields(self) -> Self:
        if (self.status != "open") != (self.resolved_at is not None):
            raise ValueError("resolved_at must be set if and only if status is not 'open'")
        self.related_files = sorted_unique(self.related_files)
        return self


class Requirement(ItemBase):
    ID_PREFIX: ClassVar[str] = "req"

    text: Text1000
    category: Literal["functional", "non_functional"] | None = None
    status: Literal["active", "met", "dropped"]


class Constraint(ItemBase):
    ID_PREFIX: ClassVar[str] = "con"

    text: Text1000
    category: Literal["security", "performance", "compliance", "technical", "business", "other"]
    status: Literal["active", "dropped"]


class StateNote(ItemBase):
    """A statement about the current state of the project (``current_state`` section)."""

    ID_PREFIX: ClassVar[str] = "st"

    text: Text1000
    status: Literal["active", "dropped"]


class NextAction(ItemBase):
    ID_PREFIX: ClassVar[str] = "nxt"

    text: Text1000
    related_task_id: ItemId | None = None
    status: Literal["active", "dropped"]

    @model_validator(mode="after")
    def _check_refs(self) -> Self:
        expect_prefix(self.related_task_id, "task", "related_task_id")
        return self


class Preference(ItemBase):
    ID_PREFIX: ClassVar[str] = "pref"

    text: Text500
    status: Literal["active", "dropped"]


class TechStackItem(ItemBase):
    ID_PREFIX: ClassVar[str] = "tech"

    name: Text80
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
    version: Text40 | None = None
    notes: Text300 | None = None


class ImportantFile(ItemBase):
    ID_PREFIX: ClassVar[str] = "file"

    path: RelPath
    purpose: Text500 | None = None
    related_task_ids: list[ItemId] = Field(default_factory=list, max_length=20)
    notes: Text1000 | None = None

    @model_validator(mode="after")
    def _check_refs(self) -> Self:
        for task_id in self.related_task_ids:
            expect_prefix(task_id, "task", "related_task_ids")
        self.related_task_ids = sorted_unique(self.related_task_ids)
        return self
