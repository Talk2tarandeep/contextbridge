"""The authorization matrix (PLAN §18.4). Pure: no I/O.

Effective permission = the member role's capability, further limited by the token's permission
when the caller uses an API token. A caller with no role on a project is never allowed.
"""

from enum import StrEnum
from typing import Final

from contextbridge_core.schema.auth import Role, TokenPermission


class Action(StrEnum):
    # context, versions, diff, handoffs, git state
    READ = "read"
    # imports, save_context / update_context, sessions, handoff creation
    PROPOSE = "propose"
    # apply proposals, direct edits, archive, restore, resolve conflicts,
    # release quarantine, git sync
    WRITE = "write"
    # project settings, members, tokens, delete project, audit log
    ADMIN = "admin"


_ALL: Final = frozenset(Action)

ROLE_ACTIONS: Final[dict[Role, frozenset[Action]]] = {
    "viewer": frozenset({Action.READ}),
    "editor": frozenset({Action.READ, Action.PROPOSE, Action.WRITE}),
    "owner": _ALL,
}

TOKEN_ACTIONS: Final[dict[TokenPermission, frozenset[Action]]] = {
    "read": frozenset({Action.READ}),
    "propose": frozenset({Action.READ, Action.PROPOSE}),
    "write": frozenset({Action.READ, Action.PROPOSE, Action.WRITE}),
    "admin": _ALL,
}


def is_allowed(
    role: Role | None, action: Action, token_permission: TokenPermission | None = None
) -> bool:
    if role is None:
        return False
    if action not in ROLE_ACTIONS[role]:
        return False
    return token_permission is None or action in TOKEN_ACTIONS[token_permission]
