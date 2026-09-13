"""``SqlContentStore``: reads and writes ``ContextContent`` against the relational head tables
(ADR-004: "relational head plus immutable JSON snapshots").

The current head state lives relationally — the item tables (``WHERE archived_at IS NULL``) plus
``context_heads``' document columns — not in ``context_versions.snapshot``, which is an immutable
copy taken at each commit. ``load`` assembles a ``ContextContent`` from those rows; ``save``
reconciles them to match a new one: an id present in the new content but not in the database is
added (or unarchived, if that id was archived before); an id no longer present is archived; an id
in both is updated. This is invariant I1's other half — ``ContextService.commit`` writes the
matching ``context_versions`` row separately, in the same transaction.
"""

from datetime import datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from contextbridge_core.domain.normalize import simple_norm
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.infra.db.models import (
    Bug,
    ContextHead,
    ContextNote,
    Decision,
    FailedAttempt,
    ProjectFile,
    Task,
    TechStackItem,
)
from contextbridge_core.infra.db.repositories import (
    SECTION_TO_KIND,
    ContextHeadRepository,
    item_repository,
)
from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent
from contextbridge_core.schema.items import Bug as SchemaBug
from contextbridge_core.schema.items import (
    Constraint,
    ImportantFile,
    ItemBase,
    NextAction,
    Preference,
    Provenance,
    Requirement,
    StateNote,
)
from contextbridge_core.schema.items import Decision as SchemaDecision
from contextbridge_core.schema.items import FailedAttempt as SchemaFailedAttempt
from contextbridge_core.schema.items import Task as SchemaTask
from contextbridge_core.schema.items import TechStackItem as SchemaTechStackItem

_ROW_CLASS: Final[dict[str, type[Any]]] = {
    "tasks": Task,
    "decisions": Decision,
    "failed_attempts": FailedAttempt,
    "bugs": Bug,
    "tech_stack": TechStackItem,
    "important_files": ProjectFile,
    **dict.fromkeys(SECTION_TO_KIND, ContextNote),
}


def _dump_provenance(provenance: Provenance | None) -> dict[str, Any] | None:
    return provenance.model_dump(mode="json") if provenance is not None else None


def _item_columns(item: ItemBase, project_id: str) -> dict[str, Any]:
    p = item.provenance
    return dict(
        id=item.id,
        project_id=project_id,
        priority=item.priority,
        priority_locked=item.priority_locked,
        created_in_version=p.created_in_version,
        updated_in_version=p.updated_in_version,
        source_kind=p.source_kind,
        source_session_id=p.session_id,
        source_agent=p.agent,
        evidence=p.evidence,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _note_kwargs(
    section: str, item: Requirement | Constraint | StateNote | NextAction | Preference
) -> dict[str, Any]:
    category = item.category if isinstance(item, Requirement | Constraint) else None
    related_task_id = item.related_task_id if isinstance(item, NextAction) else None
    return {
        "kind": SECTION_TO_KIND[section],
        "text": item.text,
        "text_norm": simple_norm(item.text),
        "status": item.status,
        "category": category,
        "related_task_id": related_task_id,
        "sort_order": 0,
    }


def _row_kwargs(section: str, item: ItemBase, project_id: str) -> dict[str, Any]:
    """The schema item's fields, translated into the ORM row's columns — including the ``_norm``
    columns, which exist only at this (storage) layer, never in ``ContextContent`` itself.

    Dispatches on the item's own type (not ``section``), so mypy narrows each branch to the
    concrete schema class and every attribute access is checked.
    """
    base = _item_columns(item, project_id)
    if isinstance(item, SchemaTask):
        return {
            **base,
            "title": item.title,
            "title_norm": simple_norm(item.title),
            "description": item.description,
            "status": item.status,
            "blocked_reason": item.blocked_reason,
            "status_changed_at": item.status_changed_at,
            "completed_at": item.completed_at,
            "related_files": list(item.related_files),
            "sort_order": 0,
        }
    if isinstance(item, SchemaDecision):
        return {
            **base,
            "key": item.key,
            "decision": item.decision,
            "value_norm": item.value_norm,
            "reason": item.reason,
            "alternatives": list(item.alternatives),
            "status": item.status,
            "supersedes_id": item.supersedes,
            "decided_at": item.decided_at,
        }
    if isinstance(item, SchemaFailedAttempt):
        return {
            **base,
            "attempt": item.attempt,
            "attempt_norm": simple_norm(item.attempt),
            "outcome": item.outcome,
            "reason": item.reason,
            "recommendation": item.recommendation,
            "do_not_repeat": item.do_not_repeat,
            "related_task_id": item.related_task_id,
            "related_decision_key": item.related_decision_key,
            "attempted_at": item.attempted_at,
        }
    if isinstance(item, SchemaBug):
        return {
            **base,
            "title": item.title,
            "title_norm": simple_norm(item.title),
            "description": item.description,
            "severity": item.severity,
            "status": item.status,
            "reproduction": item.reproduction,
            "related_files": list(item.related_files),
            "resolved_at": item.resolved_at,
        }
    if isinstance(item, SchemaTechStackItem):
        return {
            **base,
            "name": item.name,
            "name_norm": simple_norm(item.name),
            "category": item.category,
            "version": item.version,
            "notes": item.notes,
        }
    if isinstance(item, ImportantFile):
        return {
            **base,
            "path": item.path,
            "purpose": item.purpose,
            "related_task_ids": list(item.related_task_ids),
            "notes": item.notes,
        }
    if isinstance(item, Requirement | Constraint | StateNote | NextAction | Preference):
        return {**base, **_note_kwargs(section, item)}
    raise ValueError(f"unknown item type {type(item).__name__}")  # pragma: no cover


def _provenance_from_row(row: Any) -> dict[str, Any]:
    return dict(
        created_in_version=row.created_in_version,
        updated_in_version=row.updated_in_version,
        source_kind=row.source_kind,
        session_id=row.source_session_id,
        agent=row.source_agent,
        evidence=row.evidence,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _item_from_row(section: str, row: Any) -> dict[str, Any]:
    """The reverse of ``_row_kwargs``. ``superseded_by`` is deliberately omitted:
    ``ContextContent`` derives it from every decision's ``supersedes`` link."""
    base = dict(
        id=row.id,
        priority=row.priority,
        priority_locked=row.priority_locked,
        provenance=_provenance_from_row(row),
    )
    if section == "tasks":
        return {
            **base,
            "title": row.title,
            "description": row.description,
            "status": row.status,
            "blocked_reason": row.blocked_reason,
            "status_changed_at": row.status_changed_at,
            "completed_at": row.completed_at,
            "related_files": list(row.related_files),
        }
    if section == "decisions":
        return {
            **base,
            "key": row.key,
            "decision": row.decision,
            "value_norm": row.value_norm,
            "reason": row.reason,
            "alternatives": list(row.alternatives),
            "status": row.status,
            "supersedes": row.supersedes_id,
            "decided_at": row.decided_at,
        }
    if section == "failed_attempts":
        return {
            **base,
            "attempt": row.attempt,
            "outcome": row.outcome,
            "reason": row.reason,
            "recommendation": row.recommendation,
            "do_not_repeat": row.do_not_repeat,
            "related_task_id": row.related_task_id,
            "related_decision_key": row.related_decision_key,
            "attempted_at": row.attempted_at,
        }
    if section == "bugs":
        return {
            **base,
            "title": row.title,
            "description": row.description,
            "severity": row.severity,
            "status": row.status,
            "reproduction": row.reproduction,
            "related_files": list(row.related_files),
            "resolved_at": row.resolved_at,
        }
    if section == "tech_stack":
        return {
            **base,
            "name": row.name,
            "category": row.category,
            "version": row.version,
            "notes": row.notes,
        }
    if section == "important_files":
        return {
            **base,
            "path": row.path,
            "purpose": row.purpose,
            "related_task_ids": list(row.related_task_ids),
            "notes": row.notes,
        }
    if section in SECTION_TO_KIND:
        result = {**base, "text": row.text, "status": row.status}
        if section in ("requirements", "constraints"):
            result["category"] = row.category
        if section == "next_actions":
            result["related_task_id"] = row.related_task_id
        return result
    raise ValueError(f"unknown section {section!r}")  # pragma: no cover


class SqlContentStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_head(self, project_id: str) -> int:
        """The current head version number. On PostgreSQL this takes a row lock for the rest of
        the transaction (§10.2 step 2); on SQLite the whole write transaction is already
        serialized by ``BEGIN IMMEDIATE`` (``infra/db/engine.py``)."""
        stmt = select(ContextHead.head_number).where(ContextHead.project_id == project_id)
        if self._session.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        head_number = self._session.scalars(stmt).one_or_none()
        if head_number is None:
            raise ContextBridgeError(
                ErrorCode.INTERNAL_ERROR, f"Project {project_id} has no context head."
            )
        return head_number

    def load(self, project_id: str) -> ContextContent:
        head = ContextHeadRepository(self._session).get(project_id)
        if head is None:
            raise ContextBridgeError(
                ErrorCode.INTERNAL_ERROR, f"Project {project_id} has no context head."
            )
        field_provenance = head.field_provenance
        data: dict[str, Any] = {
            "project": {
                "description": {
                    "text": head.description,
                    "provenance": field_provenance.get("description"),
                },
                "goal": {"text": head.goal, "provenance": field_provenance.get("goal")},
            },
            "architecture": {
                **head.architecture,
                "provenance": field_provenance.get("architecture"),
            },
            "environment": {**head.environment, "provenance": field_provenance.get("environment")},
        }
        for section in ITEM_SECTIONS:
            repo = item_repository(self._session, section)
            data[section] = [_item_from_row(section, row) for row in repo.list_active(project_id)]
        return ContextContent(**data)

    def save(
        self,
        project_id: str,
        content: ContextContent,
        *,
        version_id: str,
        version_number: int,
        content_hash: str,
        now: datetime,
    ) -> None:
        heads = ContextHeadRepository(self._session)
        head = heads.get(project_id)
        field_provenance = {
            "description": _dump_provenance(content.project.description.provenance),
            "goal": _dump_provenance(content.project.goal.provenance),
            "architecture": _dump_provenance(content.architecture.provenance),
            "environment": _dump_provenance(content.environment.provenance),
        }
        architecture_json = content.architecture.model_dump(mode="json", exclude={"provenance"})
        environment_json = content.environment.model_dump(mode="json", exclude={"provenance"})
        if head is None:
            head = ContextHead(
                project_id=project_id,
                head_number=version_number,
                head_version_id=version_id,
                description=content.project.description.text,
                goal=content.project.goal.text,
                architecture=architecture_json,
                environment=environment_json,
                field_provenance=field_provenance,
                content_hash=content_hash,
                updated_at=now,
            )
            heads.add(project_id, head)
        else:
            head.head_number = version_number
            head.head_version_id = version_id
            head.description = content.project.description.text
            head.goal = content.project.goal.text
            head.architecture = architecture_json
            head.environment = environment_json
            head.field_provenance = field_provenance
            head.content_hash = content_hash
            head.updated_at = now

        for section in ITEM_SECTIONS:
            self._reconcile_section(
                project_id, section, content.section(section), version_number, now
            )

    def _reconcile_section(
        self,
        project_id: str,
        section: str,
        new_items: list[ItemBase],
        version_number: int,
        now: datetime,
    ) -> None:
        repo = item_repository(self._session, section)
        row_class = _ROW_CLASS[section]
        existing_by_id = {row.id: row for row in repo.list_all(project_id)}
        seen: set[str] = set()
        for item in new_items:
            seen.add(item.id)
            kwargs = _row_kwargs(section, item, project_id)
            kwargs["archived_at"] = None
            kwargs["archived_in_version"] = None
            row = existing_by_id.get(item.id)
            if row is None:
                repo.add(project_id, row_class(**kwargs))
            else:
                for key, value in kwargs.items():
                    setattr(row, key, value)
        for row_id, row in existing_by_id.items():
            if row_id not in seen and row.archived_at is None:
                row.archived_at = now
                row.archived_in_version = version_number
