"""Repositories: the only code that queries the database (PLAN §6, §15.9).

A repository is bound to one ``Session`` (one transaction), so a service can combine several
repositories in a single unit of work.

Project isolation rule: every method of a project-scoped repository takes ``project_id`` as its
first argument and filters on it, so a by-id lookup is always ``WHERE project_id = ? AND id = ?``
and an id from another project finds nothing (no IDOR). ``test_repositories.py`` inspects the
signatures. ``UserRepository``, ``LoginLinkRepository`` and ``ApiTokenRepository`` are global:
users, sign-in links, and API tokens belong to a person, not to a project (an MCP token is scoped
to one project via its own ``scope_project_id`` column, but the row itself is still looked up by
the person who owns it). ``ProjectRepository.list_for_owner`` is the one deliberate exception:
discovering which projects an owner has cannot itself be scoped by a project_id.
"""

from dataclasses import fields
from datetime import datetime
from typing import Any, Final, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.orm import Session

from contextbridge_core.domain.auth import (
    ApiTokenRecord,
    LoginLinkRecord,
    RefreshTokenRecord,
    UserRecord,
)
from contextbridge_core.infra.db.models import (
    AgentSession,
    ApiToken,
    AuditLog,
    Bug,
    Conflict,
    ContextHead,
    ContextNote,
    ContextVersion,
    Decision,
    FailedAttempt,
    GitSnapshot,
    Handoff,
    Import,
    ItemColumns,
    Job,
    LlmInteraction,
    LoginLink,
    Project,
    ProjectFile,
    ProjectMember,
    ProjectRow,
    Proposal,
    RefreshToken,
    Task,
    TechStackItem,
    User,
)
from contextbridge_core.schema.auth import Role


def _check_owner(project_id: str, row_project_id: str | None) -> None:
    if row_project_id != project_id:
        raise ValueError("the row belongs to a different project than the one given")


# ============================================================================ global


_USER_FIELDS = tuple(field.name for field in fields(UserRecord))


class UserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, user: UserRecord) -> None:
        self._session.add(User(**{name: getattr(user, name) for name in _USER_FIELDS}))
        self._session.flush()  # surface unique-constraint violations here, not at commit

    def save(self, user: UserRecord) -> None:
        row = self._session.get(User, user.id)
        if row is None:
            raise LookupError(f"user {user.id} does not exist")
        for name in _USER_FIELDS:
            setattr(row, name, getattr(user, name))

    def get(self, user_id: str) -> UserRecord | None:
        row = self._session.get(User, user_id)
        return _user_record(row) if row is not None else None

    def get_by_email(self, email: str) -> UserRecord | None:
        row = self._session.scalars(select(User).where(User.email == email)).one_or_none()
        return _user_record(row) if row is not None else None

    def get_local_owner(self) -> UserRecord | None:
        stmt = select(User).where(User.is_local_owner.is_(True))
        row = self._session.scalars(stmt).one_or_none()
        return _user_record(row) if row is not None else None


def _user_record(row: User) -> UserRecord:
    return UserRecord(**{name: getattr(row, name) for name in _USER_FIELDS})


class LoginLinkRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, link: LoginLinkRecord) -> None:
        self._session.add(
            LoginLink(
                id=link.id,
                user_id=link.user_id,
                code_hash=link.code_hash,
                expires_at=link.expires_at,
                used_at=link.used_at,
                created_at=link.created_at,
            )
        )

    def consume(self, code_hash: str, now: datetime) -> LoginLinkRecord | None:
        """Atomically mark a valid link as used; None if unknown, used, or expired.

        A single conditional UPDATE: when two requests race with the same code, the database
        lets exactly one of them change the row.
        """
        result = self._session.execute(
            update(LoginLink)
            .where(
                LoginLink.code_hash == code_hash,
                LoginLink.used_at.is_(None),
                LoginLink.expires_at > now,
            )
            .values(used_at=now)
            .execution_options(synchronize_session=False)
        )
        if cast(CursorResult[Any], result).rowcount != 1:
            return None
        row = self._session.scalars(select(LoginLink).where(LoginLink.code_hash == code_hash)).one()
        return LoginLinkRecord(
            id=row.id,
            user_id=row.user_id,
            code_hash=row.code_hash,
            expires_at=row.expires_at,
            used_at=row.used_at,
            created_at=row.created_at,
        )


_API_TOKEN_FIELDS = tuple(field.name for field in fields(ApiTokenRecord))


class ApiTokenRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: ApiTokenRecord) -> None:
        self._session.add(ApiToken(**{name: getattr(token, name) for name in _API_TOKEN_FIELDS}))
        self._session.flush()  # surface the token_hash uniqueness violation here, not at commit

    def get(self, token_id: str) -> ApiTokenRecord | None:
        row = self._session.get(ApiToken, token_id)
        return _api_token_record(row) if row is not None else None

    def get_by_hash(self, token_hash: str) -> ApiTokenRecord | None:
        stmt = select(ApiToken).where(ApiToken.token_hash == token_hash)
        row = self._session.scalars(stmt).one_or_none()
        return _api_token_record(row) if row is not None else None

    def list_for_user(self, user_id: str) -> list[ApiTokenRecord]:
        stmt = select(ApiToken).where(ApiToken.user_id == user_id).order_by(ApiToken.created_at)
        return [_api_token_record(row) for row in self._session.scalars(stmt)]

    def touch_last_used(self, token_id: str, now: datetime) -> None:
        row = self._session.get(ApiToken, token_id)
        if row is not None:
            row.last_used_at = now

    def revoke(self, token_id: str, now: datetime) -> bool:
        row = self._session.get(ApiToken, token_id)
        if row is None or row.revoked_at is not None:
            return False
        row.revoked_at = now
        return True


def _api_token_record(row: ApiToken) -> ApiTokenRecord:
    return ApiTokenRecord(**{name: getattr(row, name) for name in _API_TOKEN_FIELDS})


_REFRESH_TOKEN_FIELDS = tuple(field.name for field in fields(RefreshTokenRecord))


class RefreshTokenRepository:
    """Cloud password sign-in only (PLAN §18.3, §19 Phase 16)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: RefreshTokenRecord) -> None:
        self._session.add(
            RefreshToken(**{name: getattr(token, name) for name in _REFRESH_TOKEN_FIELDS})
        )
        self._session.flush()  # surface the token_hash uniqueness violation here, not at commit

    def get_by_hash(self, token_hash: str) -> RefreshTokenRecord | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        row = self._session.scalars(stmt).one_or_none()
        return _refresh_token_record(row) if row is not None else None

    def revoke(self, token_id: str, now: datetime) -> None:
        row = self._session.get(RefreshToken, token_id)
        if row is not None and row.revoked_at is None:
            row.revoked_at = now

    def revoke_family(self, family_id: str, now: datetime) -> None:
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        self._session.execute(stmt)


def _refresh_token_record(row: RefreshToken) -> RefreshTokenRecord:
    return RefreshTokenRecord(**{name: getattr(row, name) for name in _REFRESH_TOKEN_FIELDS})


# ============================================================================ project-scoped


class ProjectRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, project_id: str, project: Project) -> None:
        _check_owner(project_id, project.id)
        self._session.add(project)

    def get(self, project_id: str) -> Project | None:
        return self._session.get(Project, project_id)

    def delete(self, project_id: str) -> bool:
        """Delete a project and, through ON DELETE CASCADE, everything it owns (§6.1). Audit
        entries survive with project_id set to NULL. Callers confirm with the slug first."""
        result = self._session.execute(delete(Project).where(Project.id == project_id))
        return cast(CursorResult[Any], result).rowcount == 1

    def list_for_owner(self, owner_id: str) -> list[Project]:
        """Discovering which projects an owner has cannot itself be scoped by a project_id — the
        one deliberate exception to the project_id-first rule (see module docstring)."""
        stmt = select(Project).where(Project.owner_id == owner_id).order_by(Project.created_at)
        return list(self._session.scalars(stmt))

    def get_by_slug(self, owner_id: str, slug: str) -> Project | None:
        """Resolves ``--project <slug>`` at MCP startup (PLAN §15.3), before there is a token to
        authenticate with. Another deliberate exception to the project_id-first rule: finding the
        project *is* the query, same reasoning as ``list_for_owner``."""
        stmt = select(Project).where(Project.owner_id == owner_id, Project.slug == slug)
        return self._session.scalars(stmt).one_or_none()


class MembershipRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def set_role(self, project_id: str, user_id: str, role: Role, now: datetime) -> None:
        row = self._session.get(ProjectMember, (project_id, user_id))
        if row is None:
            self._session.add(
                ProjectMember(project_id=project_id, user_id=user_id, role=role, added_at=now)
            )
        else:
            row.role = role
        self._session.flush()

    def role_of(self, project_id: str, user_id: str) -> Role | None:
        stmt = select(ProjectMember.role).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == user_id
        )
        role = self._session.scalars(stmt).one_or_none()
        return cast(Role | None, role)


class ContextHeadRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, project_id: str, head: ContextHead) -> None:
        _check_owner(project_id, head.project_id)
        self._session.add(head)

    def get(self, project_id: str) -> ContextHead | None:
        return self._session.get(ContextHead, project_id)


class ScopedRepository[RowT: ProjectRow]:
    """get / list / add for a table whose rows belong to one project."""

    _model: type[RowT]

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, project_id: str, row_id: str) -> RowT | None:
        stmt = select(self._model).where(
            self._model.project_id == project_id, self._model.id == row_id
        )
        return self._session.scalars(stmt).one_or_none()

    def list_all(self, project_id: str) -> list[RowT]:
        stmt = select(self._model).where(self._model.project_id == project_id)
        return list(self._session.scalars(stmt.order_by(self._model.id)))

    def add(self, project_id: str, row: RowT) -> None:
        _check_owner(project_id, row.project_id)
        self._session.add(row)


class ItemRepository[ItemT: ItemColumns](ScopedRepository[ItemT]):
    """Context items are never hard-deleted, so there is no delete method (§6.1)."""

    def list_active(self, project_id: str) -> list[ItemT]:
        stmt = select(self._model).where(
            self._model.project_id == project_id, self._model.archived_at.is_(None)
        )
        return list(self._session.scalars(stmt.order_by(self._model.id)))


class TaskRepository(ItemRepository[Task]):
    _model = Task


class DecisionRepository(ItemRepository[Decision]):
    _model = Decision


class FailedAttemptRepository(ItemRepository[FailedAttempt]):
    _model = FailedAttempt


class BugRepository(ItemRepository[Bug]):
    _model = Bug


class ContextNoteRepository(ItemRepository[ContextNote]):
    _model = ContextNote


class TechStackRepository(ItemRepository[TechStackItem]):
    _model = TechStackItem


class ProjectFileRepository(ItemRepository[ProjectFile]):
    _model = ProjectFile


class ContextNoteKindRepository:
    """Presents one ``kind`` of ``context_notes`` (requirement, constraint, current_state,
    next_action, or preference) as if it were its own item repository (PLAN §6.5: five
    ``ContextContent`` sections share this one table, distinguished by ``kind``)."""

    def __init__(self, session: Session, kind: str) -> None:
        self._repo = ContextNoteRepository(session)
        self._kind = kind

    def get(self, project_id: str, row_id: str) -> ContextNote | None:
        row = self._repo.get(project_id, row_id)
        return row if row is not None and row.kind == self._kind else None

    def list_active(self, project_id: str) -> list[ContextNote]:
        return [row for row in self._repo.list_active(project_id) if row.kind == self._kind]

    def list_all(self, project_id: str) -> list[ContextNote]:
        return [row for row in self._repo.list_all(project_id) if row.kind == self._kind]

    def add(self, project_id: str, row: ContextNote) -> None:
        row.kind = self._kind  # enforced regardless of what the caller set
        self._repo.add(project_id, row)


# ContextContent section -> the table (and, for context_notes, the `kind`) that stores it.
SECTION_TO_KIND: Final[dict[str, str]] = {
    "requirements": "requirement",
    "constraints": "constraint",
    "current_state": "current_state",
    "next_actions": "next_action",
    "preferences": "preference",
}
_ITEM_REPOSITORY_CLASS: Final[dict[str, type[Any]]] = {
    "tasks": TaskRepository,
    "decisions": DecisionRepository,
    "failed_attempts": FailedAttemptRepository,
    "bugs": BugRepository,
    "tech_stack": TechStackRepository,
    "important_files": ProjectFileRepository,
}
ItemRepositoryLike = (
    TaskRepository
    | DecisionRepository
    | FailedAttemptRepository
    | BugRepository
    | TechStackRepository
    | ProjectFileRepository
    | ContextNoteKindRepository
)


def item_repository(session: Session, section: str) -> ItemRepositoryLike:
    """The repository backing one ``ContextContent`` item section, hiding which of the 7 tables
    (and, for 5 of the 11 sections, which ``kind``) actually stores it."""
    if section in SECTION_TO_KIND:
        return ContextNoteKindRepository(session, SECTION_TO_KIND[section])
    if section not in _ITEM_REPOSITORY_CLASS:
        raise ValueError(f"'{section}' is not an item section")
    return cast(ItemRepositoryLike, _ITEM_REPOSITORY_CLASS[section](session))


class AgentSessionRepository(ScopedRepository[AgentSession]):
    _model = AgentSession


class ImportRepository(ScopedRepository[Import]):
    _model = Import


class HandoffRepository(ScopedRepository[Handoff]):
    _model = Handoff


class JobRepository(ScopedRepository[Job]):
    _model = Job


def list_running_jobs(session: Session) -> list[Job]:
    """Every ``running`` job, across all projects (PLAN §4.7's startup sweep). A plain function,
    not a repository method: it is deliberately not project-scoped, so it cannot satisfy
    ``test_every_project_scoped_method_takes_project_id_first``'s rule by construction."""
    return list(session.scalars(select(Job).where(Job.status == "running")))


def get_job_by_id(session: Session, job_id: str) -> Job | None:
    """A job by id alone, before its ``project_id`` is known. Used only by ``GET /jobs/{id}``
    (PLAN §14.1: that route is not nested under a project) and the background job runner, both of
    which authorize (or simply belong to the server, not a request) against the row's own
    ``project_id`` once it is loaded, so this cannot leak another project's job contents."""
    return session.get(Job, job_id)


class GitSnapshotRepository(ScopedRepository[GitSnapshot]):
    _model = GitSnapshot

    def get_latest(self, project_id: str) -> GitSnapshot | None:
        """Ordered by id (a ULID, so lexicographic order is creation order) rather than
        ``taken_at``: a frozen test clock can give two snapshots the identical timestamp within one
        rate-limit window, but their ids are always distinct and already in creation order."""
        stmt = (
            select(GitSnapshot)
            .where(GitSnapshot.project_id == project_id)
            .order_by(GitSnapshot.id.desc())
            .limit(1)
        )
        return self._session.scalars(stmt).one_or_none()

    def prune_old(self, project_id: str, *, keep: int) -> None:
        """Retention: the newest ``keep`` snapshots per project (PLAN §6.7)."""
        stmt = (
            select(GitSnapshot.id)
            .where(GitSnapshot.project_id == project_id)
            .order_by(GitSnapshot.id.desc())
            .offset(keep)
        )
        stale_ids = list(self._session.scalars(stmt))
        if stale_ids:
            self._session.execute(delete(GitSnapshot).where(GitSnapshot.id.in_(stale_ids)))


class ProposalRepository(ScopedRepository[Proposal]):
    _model = Proposal

    def list_pending(self, project_id: str) -> list[Proposal]:
        stmt = select(Proposal).where(
            Proposal.project_id == project_id, Proposal.status == "pending"
        )
        return list(self._session.scalars(stmt))

    def count_pending(self, project_id: str) -> int:
        return len(self.list_pending(project_id))


class ConflictRepository(ScopedRepository[Conflict]):
    _model = Conflict

    def get_unresolved_by_fingerprint(self, project_id: str, fingerprint: str) -> Conflict | None:
        """Checked before every insert, rather than relying on catching the unique-index violation
        (PLAN §6's partial unique index on (project_id, fingerprint) WHERE unresolved): this way a
        transaction with several new conflicts never has to recover from a mid-transaction
        constraint error just to skip one duplicate."""
        stmt = select(Conflict).where(
            Conflict.project_id == project_id,
            Conflict.fingerprint == fingerprint,
            Conflict.status == "unresolved",
        )
        return self._session.scalars(stmt).one_or_none()

    def list_by_status(self, project_id: str, status: str | None) -> list[Conflict]:
        stmt = select(Conflict).where(Conflict.project_id == project_id)
        if status is not None:
            stmt = stmt.where(Conflict.status == status)
        return list(self._session.scalars(stmt.order_by(Conflict.id.desc())))


class LlmInteractionRepository(ScopedRepository[LlmInteraction]):
    _model = LlmInteraction


class ContextVersionRepository:
    """Append-only history (invariant I6): versions are added and read, never updated or
    deleted. Only project deletion removes them."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, project_id: str, version: ContextVersion) -> None:
        _check_owner(project_id, version.project_id)
        self._session.add(version)

    def get(self, project_id: str, number: int) -> ContextVersion | None:
        stmt = select(ContextVersion).where(
            ContextVersion.project_id == project_id, ContextVersion.number == number
        )
        return self._session.scalars(stmt).one_or_none()

    def list_all(self, project_id: str) -> list[ContextVersion]:
        stmt = select(ContextVersion).where(ContextVersion.project_id == project_id)
        return list(self._session.scalars(stmt.order_by(ContextVersion.number)))


class AuditLogRepository:
    """Append-only audit trail: entries are added and read, never updated or deleted."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, project_id: str | None, entry: AuditLog) -> None:
        if entry.project_id != project_id:
            raise ValueError("the audit entry belongs to a different project than the one given")
        self._session.add(entry)

    def list_for_project(self, project_id: str, *, limit: int = 100) -> list[AuditLog]:
        stmt = (
            select(AuditLog)
            .where(AuditLog.project_id == project_id)
            .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt))


def new_audit_log(
    entry_id: str,
    project_id: str | None,
    *,
    actor_kind: str,
    actor_user_id: str | None,
    actor_token_id: str | None,
    action: str,
    now: datetime,
    entity_type: str | None = None,
    entity_id: str | None = None,
    request_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Build one audit row (PLAN §19 Phase 16 acceptance 3). Every service that writes audit
    entries shares this builder so the row shape cannot drift between call sites. The id is
    generated by the caller (``new_id("aud")``): id generation is a services-layer concern."""
    return AuditLog(
        id=entry_id,
        occurred_at=now,
        actor_kind=actor_kind,
        actor_user_id=actor_user_id,
        actor_token_id=actor_token_id,
        project_id=project_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        request_id=request_id,
        ip=ip,
        user_agent=user_agent,
        metadata_={},
    )
