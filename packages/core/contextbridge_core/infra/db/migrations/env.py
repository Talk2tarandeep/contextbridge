"""Alembic environment.

Programmatic use (``Database.upgrade``) passes an open connection, so SQLite's PRAGMAs
(foreign_keys, WAL) apply to migrations too. The ``alembic`` command line builds the same
``Database`` from ``CB_DATABASE_URL`` (or the local SQLite default), so no URL or password is ever
written into ``alembic.ini``.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection

from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import Base
from contextbridge_core.settings import CoreSettings

config = context.config


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite cannot ALTER most things
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported.")

shared = config.attributes.get("connection")
if shared is not None:
    run_migrations(shared)
else:
    if config.config_file_name is not None:
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    database = Database.from_settings(CoreSettings())
    print(f"Database: {database.describe()}")
    try:
        with database.engine.begin() as connection:
            run_migrations(connection)
    finally:
        database.close()
