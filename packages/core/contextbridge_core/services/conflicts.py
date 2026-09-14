"""``ConflictService``: list and resolve conflicts (PLAN §9.9, §14.1).

A conflict is created (as ``unresolved``, or already resolved by an inline apply-time choice) by
``ImportService.apply_proposal``. This service covers what happens after: listing them, and
resolving the ones left ``unresolved`` — the obsolete-dismiss check, and applying `keep_existing`/
`accept_incoming`/`custom` as a new commit.
"""

from typing import Any

from contextbridge_core.domain.authz import Action
from contextbridge_core.domain.merge import existing_item_fields, op_from_entity
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.infra.db.content_store import SqlContentStore
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import Conflict
from contextbridge_core.infra.db.repositories import ConflictRepository, ContextHeadRepository
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.conflicts import ConflictView, ResolveConflictRequest
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.services.auth import AuthService
from contextbridge_core.services.context import ContextService
from contextbridge_core.services.interfaces import Clock


def _to_view(row: Conflict) -> ConflictView:
    return ConflictView(
        id=row.id,
        kind=row.kind,  # type: ignore[arg-type]
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        entity_key=row.entity_key,
        existing_value=row.existing_value,
        incoming_value=row.incoming_value,
        incoming_evidence=row.incoming_evidence,
        status=row.status,  # type: ignore[arg-type]
        resolution_note=row.resolution_note,
        detected_at_version=row.detected_at_version,
        resolved_in_version=row.resolved_in_version,
        created_at=row.created_at,
        resolved_at=row.resolved_at,
    )


def _current_value(content: ContextContent, entity_type: str, entity_id: str | None) -> Any:
    if entity_type in ("goal", "description"):
        text = getattr(content.project, entity_type).text
        return {"text": text} if text else None
    if entity_id is None:
        return None
    item = next((i for i in content.section(entity_type) if i.id == entity_id), None)  # type: ignore[arg-type]
    return None if item is None else existing_item_fields(entity_type, item)


class ConflictService:
    def __init__(
        self, database: Database, context: ContextService, auth: AuthService, clock: Clock
    ) -> None:
        self._db = database
        self._context = context
        self._auth = auth
        self._clock = clock

    def list_conflicts(
        self, actor: Actor, project_id: str, status: str | None
    ) -> list[ConflictView]:
        self._auth.authorize(actor, project_id, Action.READ)
        with self._db.transaction() as session:
            rows = ConflictRepository(session).list_by_status(project_id, status)
            return [_to_view(row) for row in rows]

    def resolve_conflict(
        self, actor: Actor, project_id: str, conflict_id: str, request: ResolveConflictRequest
    ) -> ConflictView:
        self._auth.authorize(actor, project_id, Action.WRITE)
        if request.choice == "custom" and request.custom_value is None:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR, "choice 'custom' needs custom_value."
            )
        now = self._clock.now()

        with self._db.transaction() as session:
            conflict = ConflictRepository(session).get(project_id, conflict_id)
            if conflict is None:
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Conflict not found.")
            if conflict.status != "unresolved":
                raise ContextBridgeError(
                    ErrorCode.VALIDATION_ERROR, f"Conflict is already '{conflict.status}'."
                )
            content = SqlContentStore(session).load(project_id)
            head = ContextHeadRepository(session).get(project_id)
            base_version = head.head_number if head is not None else 1

            current = _current_value(content, conflict.entity_type, conflict.entity_id)
            if current != conflict.existing_value:
                # PLAN §9.9: the head no longer holds `existing_value` — dismiss, don't apply a
                # decision made against a state that no longer exists.
                conflict.status = "dismissed"
                conflict.resolution_note = "OBSOLETE"
                conflict.resolved_at = now
                conflict.resolved_by_user_id = actor.user_id
                return _to_view(conflict)

            entity_type, entity_id, incoming = (
                conflict.entity_type,
                conflict.entity_id,
                conflict.incoming_value,
            )

        if request.choice == "keep_existing":
            resolved_in_version = None
        else:
            fields: dict[str, Any]
            if request.choice == "custom":
                assert request.custom_value is not None  # validated at the top of this method
                fields = request.custom_value
            else:
                fields = incoming
            op = op_from_entity(entity_type, entity_id, fields)
            commit = self._context.commit(
                actor, project_id, base_version=base_version, ops=[op], source_kind="manual",
                message=f"Resolved conflict {conflict_id}",
            )  # fmt: skip
            resolved_in_version = commit.version

        with self._db.transaction() as session:
            conflict = ConflictRepository(session).get(project_id, conflict_id)
            if conflict is None:  # pragma: no cover - can't disappear between the two transactions
                raise ContextBridgeError(ErrorCode.NOT_FOUND, "Conflict not found.")
            conflict.status = (
                "kept_existing" if request.choice == "keep_existing" else
                "accepted_incoming" if request.choice == "accept_incoming" else "custom"
            )  # fmt: skip
            conflict.resolution_note = request.note
            conflict.resolved_at = now
            conflict.resolved_by_user_id = actor.user_id
            conflict.resolved_in_version = resolved_in_version
            return _to_view(conflict)
