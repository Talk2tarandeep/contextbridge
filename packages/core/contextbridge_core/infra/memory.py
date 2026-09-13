"""In-memory stores for Phase 3. Phase 4 replaces them with SQLAlchemy repositories that have the
same methods, so the services do not change. Thread-safe: FastAPI runs sync endpoints in a pool.
"""

import threading
from dataclasses import replace
from datetime import datetime

from contextbridge_core.domain.auth import LoginLinkRecord, UserRecord
from contextbridge_core.schema.auth import Role


class InMemoryUserStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_id: dict[str, UserRecord] = {}

    def add(self, user: UserRecord) -> None:
        with self._lock:
            if any(existing.email == user.email for existing in self._by_id.values()):
                raise ValueError(f"a user with email {user.email} already exists")
            self._by_id[user.id] = user

    def save(self, user: UserRecord) -> None:
        with self._lock:
            self._by_id[user.id] = user

    def get(self, user_id: str) -> UserRecord | None:
        with self._lock:
            return self._by_id.get(user_id)

    def get_by_email(self, email: str) -> UserRecord | None:
        with self._lock:
            return next((u for u in self._by_id.values() if u.email == email), None)

    def get_local_owner(self) -> UserRecord | None:
        with self._lock:
            return next((u for u in self._by_id.values() if u.is_local_owner), None)


class InMemoryLoginLinkStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_hash: dict[str, LoginLinkRecord] = {}

    def add(self, link: LoginLinkRecord) -> None:
        with self._lock:
            self._by_hash[link.code_hash] = link

    def consume(self, code_hash: str, now: datetime) -> LoginLinkRecord | None:
        """Atomically mark a valid link as used. Returns None if unknown, used, or expired."""
        with self._lock:
            link = self._by_hash.get(code_hash)
            if link is None or link.used_at is not None or link.expires_at <= now:
                return None
            used = replace(link, used_at=now)
            self._by_hash[code_hash] = used
            return used


class InMemoryMembershipStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._roles: dict[tuple[str, str], Role] = {}

    def set_role(self, project_id: str, user_id: str, role: Role) -> None:
        with self._lock:
            self._roles[(project_id, user_id)] = role

    def role_of(self, project_id: str, user_id: str) -> Role | None:
        with self._lock:
            return self._roles.get((project_id, user_id))
