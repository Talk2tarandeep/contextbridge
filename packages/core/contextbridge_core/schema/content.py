"""ContextContent: the versioned, hashed, diffed project knowledge (PLAN §7.5, ADR-004).

Validation also puts the content into canonical form: item lists are sorted by
(created_in_version, id), set-like lists are deduplicated and sorted, and derived fields
(``Decision.superseded_by``) are computed. Two semantically equal contents therefore always
serialize, and hash, identically.
"""

from collections.abc import Iterator
from typing import Any, Final, Self

from pydantic import Field, model_validator

from contextbridge_core.schema.documents import Architecture, Environment, TextField
from contextbridge_core.schema.items import (
    Bug,
    Constraint,
    Decision,
    FailedAttempt,
    ImportantFile,
    ItemBase,
    NextAction,
    Preference,
    Requirement,
    StateNote,
    Task,
    TechStackItem,
)
from contextbridge_core.schema.primitives import CBModel, SectionName

ITEM_SECTIONS: Final[tuple[SectionName, ...]] = (
    "tech_stack",
    "requirements",
    "constraints",
    "current_state",
    "next_actions",
    "preferences",
    "tasks",
    "decisions",
    "failed_attempts",
    "bugs",
    "important_files",
)
MAX_TOTAL_ITEMS: Final = 5000


class ProjectFields(CBModel):
    description: TextField = Field(default_factory=TextField)
    goal: TextField = Field(default_factory=TextField)


class ContextContent(CBModel):
    project: ProjectFields = Field(default_factory=ProjectFields)
    architecture: Architecture = Field(default_factory=Architecture)
    environment: Environment = Field(default_factory=Environment)
    tech_stack: list[TechStackItem] = Field(default_factory=list, max_length=100)
    requirements: list[Requirement] = Field(default_factory=list, max_length=300)
    constraints: list[Constraint] = Field(default_factory=list, max_length=200)
    current_state: list[StateNote] = Field(default_factory=list, max_length=100)
    next_actions: list[NextAction] = Field(default_factory=list, max_length=50)
    preferences: list[Preference] = Field(default_factory=list, max_length=50)
    tasks: list[Task] = Field(default_factory=list, max_length=1000)
    decisions: list[Decision] = Field(default_factory=list, max_length=500)
    failed_attempts: list[FailedAttempt] = Field(default_factory=list, max_length=500)
    bugs: list[Bug] = Field(default_factory=list, max_length=500)
    important_files: list[ImportantFile] = Field(default_factory=list, max_length=500)

    # ------------------------------------------------------------------ helpers
    def section(self, name: SectionName) -> list[Any]:
        items: list[Any] = getattr(self, name)
        return items

    def iter_items(self) -> Iterator[ItemBase]:
        for name in ITEM_SECTIONS:
            yield from self.section(name)

    def item_count(self) -> int:
        return sum(len(self.section(name)) for name in ITEM_SECTIONS)

    # ------------------------------------------------------------------ validation
    @model_validator(mode="after")
    def _canonicalize_and_check(self) -> Self:
        for name in ITEM_SECTIONS:
            self.section(name).sort(key=lambda item: (item.provenance.created_in_version, item.id))
        self._check_ids()
        self._check_decisions()
        self._check_references()
        self._check_uniqueness()
        return self

    def _check_ids(self) -> None:
        seen: set[str] = set()
        all_ids = [item.id for item in self.iter_items()]
        all_ids += [component.id for component in self.architecture.components]
        for item_id in all_ids:
            if item_id in seen:
                raise ValueError(f"duplicate item id {item_id}")
            seen.add(item_id)
        if len(all_ids) > MAX_TOTAL_ITEMS:
            raise ValueError(f"a project may contain at most {MAX_TOTAL_ITEMS} items")

    def _check_decisions(self) -> None:
        active: dict[str, str] = {}
        for decision in self.decisions:
            if decision.status == "active":
                if decision.key in active:
                    raise ValueError(
                        f"more than one active decision for key '{decision.key}' "
                        f"({active[decision.key]}, {decision.id})"
                    )
                active[decision.key] = decision.id

        by_id = {decision.id: decision for decision in self.decisions}
        successor: dict[str, str] = {}
        for decision in self.decisions:
            if decision.supersedes is None:
                continue
            previous = by_id.get(decision.supersedes)
            if previous is None:
                raise ValueError(
                    f"decision {decision.id} supersedes unknown decision {decision.supersedes}"
                )
            if previous.key != decision.key:
                raise ValueError(
                    f"decision {decision.id} supersedes {previous.id}, "
                    f"which has a different key ('{previous.key}')"
                )
            if previous.status == "active":
                raise ValueError(
                    f"decision {previous.id} is superseded by {decision.id} but is still active"
                )
            if previous.id in successor:
                raise ValueError(f"decision {previous.id} is superseded by more than one decision")
            successor[previous.id] = decision.id

        for decision in self.decisions:
            expected = successor.get(decision.id)
            if decision.superseded_by is not None and decision.superseded_by != expected:
                raise ValueError(
                    f"decision {decision.id} has superseded_by={decision.superseded_by}, "
                    f"but {expected or 'no decision'} supersedes it"
                )
            decision.superseded_by = expected

    def _check_references(self) -> None:
        task_ids = {task.id for task in self.tasks}
        for failure in self.failed_attempts:
            if failure.related_task_id is not None and failure.related_task_id not in task_ids:
                raise ValueError(
                    f"failed attempt {failure.id} refers to unknown task {failure.related_task_id}"
                )
        for action in self.next_actions:
            if action.related_task_id is not None and action.related_task_id not in task_ids:
                raise ValueError(
                    f"next action {action.id} refers to unknown task {action.related_task_id}"
                )
        for important in self.important_files:
            unknown = [task_id for task_id in important.related_task_ids if task_id not in task_ids]
            if unknown:
                raise ValueError(
                    f"important file {important.id} refers to unknown task(s) {', '.join(unknown)}"
                )

    def _check_uniqueness(self) -> None:
        paths = [important.path for important in self.important_files]
        duplicates = sorted({path for path in paths if paths.count(path) > 1})
        if duplicates:
            raise ValueError(f"important file paths must be unique: {', '.join(duplicates)}")
        names = [tech.name.casefold() for tech in self.tech_stack]
        duplicate_names = sorted({name for name in names if names.count(name) > 1})
        if duplicate_names:
            raise ValueError(
                f"tech stack names must be unique (case-insensitive): {', '.join(duplicate_names)}"
            )
