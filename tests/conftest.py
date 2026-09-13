import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from contextbridge_core.infra.db.engine import Database, resolve_url
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.settings import CoreSettings
from tests.helpers import ManualClock

FIXTURES = Path(__file__).parent / "fixtures" / "contexts"
CONTENT_FIXTURE = FIXTURES / "sentinelpay_content.json"
SNAPSHOT_FIXTURE = FIXTURES / "sentinelpay_snapshot.json"
PACKAGE_FIXTURE = FIXTURES / "sentinelpay_package.contextbridge.json"
EXTRACTION_FIXTURE = FIXTURES / "sentinelpay_extraction.json"

# Set by `make test-postgres` and by the postgres leg of CI. Unset: tests use SQLite.
TEST_DATABASE_ENV = "CB_TEST_DATABASE_URL"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def content_data() -> dict[str, Any]:
    """A fresh, mutable copy of the SentinelPay ContextContent fixture."""
    data: dict[str, Any] = load(CONTENT_FIXTURE)
    return data


@pytest.fixture
def snapshot_data() -> dict[str, Any]:
    data: dict[str, Any] = load(SNAPSHOT_FIXTURE)
    return data


@pytest.fixture
def package_data() -> dict[str, Any]:
    data: dict[str, Any] = load(PACKAGE_FIXTURE)
    return data


@pytest.fixture
def extraction_data() -> dict[str, Any]:
    data: dict[str, Any] = load(EXTRACTION_FIXTURE)
    return data


# ---------------------------------------------------------------------------- database


@pytest.fixture
def database_url(tmp_path: Path) -> Iterator[str]:
    """An empty database for one test: a SQLite file in the test's temporary directory, or, when
    CB_TEST_DATABASE_URL is set, a new Postgres schema that is dropped afterwards."""
    base = os.environ.get(TEST_DATABASE_ENV)
    if not base:
        yield f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
        return
    url = resolve_url(base, tmp_path)
    schema = f"test_{uuid4().hex[:16]}"
    admin = create_engine(url)
    try:
        with admin.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
        yield scoped.render_as_string(hide_password=False)
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
    finally:
        admin.dispose()


@pytest.fixture
def database(database_url: str, tmp_path: Path) -> Iterator[Database]:
    """A database migrated to the newest schema."""
    db = Database(resolve_url(database_url, tmp_path))
    db.upgrade()
    yield db
    db.close()


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def core_settings(tmp_path: Path, database_url: str) -> CoreSettings:
    return CoreSettings(_env_file=None, data_dir=tmp_path, database_url=database_url)  # type: ignore[call-arg]


@pytest.fixture
def bridge(core_settings: CoreSettings, clock: ManualClock) -> Iterator[LocalContextBridge]:
    """A local-mode bridge on a fresh database (it migrates itself on start)."""
    instance = LocalContextBridge(core_settings, clock=clock)
    yield instance
    instance.close()
