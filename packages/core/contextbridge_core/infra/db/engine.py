"""Database engine, transactions and schema migrations (PLAN §4.6, ADR-002, ADR-015).

- Local mode: SQLite at ``<data_dir>/contextbridge.db`` (file mode 0600) with WAL,
  ``busy_timeout=5000`` and ``foreign_keys=ON``. The composite-FK project isolation depends on
  the last one (AM11).
- Postgres: ``CB_DATABASE_URL=postgresql://...`` (the psycopg 3 driver is selected for you).
"""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Connection, Engine, create_engine, event, make_url
from sqlalchemy.orm import Session, sessionmaker

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.settings import CoreSettings

SQLITE_FILE: Final = "contextbridge.db"
SQLITE_BUSY_TIMEOUT_MS: Final = 5000
MIGRATIONS: Final = "contextbridge_core.infra.db:migrations"


def resolve_url(database_url: str | None, data_dir: Path) -> URL:
    """The configured database, or the local SQLite file when none is configured."""
    if not database_url:
        return URL.create("sqlite+pysqlite", database=str(data_dir / SQLITE_FILE))
    url = make_url(database_url)
    if url.drivername in ("postgresql", "postgres"):
        url = url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() not in ("sqlite", "postgresql"):
        raise ValueError("CB_DATABASE_URL must be a sqlite:// or postgresql:// URL")
    return url


def _prepare_sqlite_file(url: URL) -> None:
    """Create the database file privately (0600) in a private directory (0700) before SQLite
    creates it with the default umask. SQLite gives the -wal and -shm files the same mode."""
    if not url.database or url.database == ":memory:":
        return
    path = Path(url.database)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    elif stat.S_IMODE(path.stat().st_mode) & 0o077:
        os.chmod(path, 0o600)


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection: Any, _record: Any) -> None:
        # Hand transaction control to SQLAlchemy (below) instead of the sqlite3 module's implicit
        # transactions, so DDL is transactional and SAVEPOINTs work.
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
        finally:
            cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(connection: Connection) -> None:
        # IMMEDIATE (not the default DEFERRED) takes the write lock at the start of the
        # transaction, not on its first write, matching PLAN §10.2 step 2 and avoiding a
        # "database is locked" error partway through a commit under concurrent writers.
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def _alembic_config(connection: Connection | None = None) -> Config:
    config = Config()
    config.set_main_option("script_location", MIGRATIONS)
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def head_revision() -> str | None:
    """The newest migration shipped with this code."""
    return ScriptDirectory.from_config(_alembic_config()).get_current_head()


class Database:
    def __init__(self, url: URL) -> None:
        self.url = url
        self.backend = url.get_backend_name()
        if self.backend == "sqlite":
            _prepare_sqlite_file(url)
            self.engine = create_engine(url)
            _configure_sqlite(self.engine)
        else:
            self.engine = create_engine(url, pool_pre_ping=True)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    @classmethod
    def from_settings(cls, settings: CoreSettings) -> "Database":
        raw = settings.database_url.get_secret_value() if settings.database_url else None
        return cls(resolve_url(raw, settings.data_dir))

    def describe(self) -> str:
        """Where the data lives, safe to print (never includes a password)."""
        if self.backend == "sqlite":
            return f"SQLite at {self.url.database}"
        return f"PostgreSQL at {self.url.render_as_string(hide_password=True)}"

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        """One unit of work: commits on success, rolls back on any exception."""
        with self._sessions.begin() as session:
            yield session

    # ------------------------------------------------------------------ migrations
    def upgrade(self, revision: str = "head") -> None:
        with self.engine.begin() as connection:
            command.upgrade(_alembic_config(connection), revision)

    def downgrade(self, revision: str = "base") -> None:
        with self.engine.begin() as connection:
            command.downgrade(_alembic_config(connection), revision)

    def current_revision(self) -> str | None:
        with self.engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()

    def ensure_schema(self, *, auto_upgrade: bool) -> None:
        """Local mode upgrades automatically. Cloud mode refuses to run on an outdated schema,
        because migrating a shared production database is an explicit operator step."""
        current, head = self.current_revision(), head_revision()
        if current == head:
            return
        if auto_upgrade:
            self.upgrade()
            return
        raise ContextBridgeError(
            ErrorCode.DATABASE_NOT_READY,
            f"The database schema is at revision {current or 'none'}, but this version needs "
            f"{head}. Run: python -m contextbridge_api.manage migrate",
        )

    def close(self) -> None:
        self.engine.dispose()
