"""Phase 6 acceptance (5): a job left ``running`` when the process dies is marked ``failed`` with
``JOB_INTERRUPTED`` the next time a bridge starts against the same database (PLAN §4.7)."""

from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.repositories import JobRepository
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.settings import CoreSettings
from tests.db import factories as f
from tests.db.factories import insert, seed_project


def test_a_running_job_is_marked_interrupted_on_the_next_start(
    database: Database, core_settings: CoreSettings
) -> None:
    owner_id, project_id = seed_project(database)
    running = f.job(project_id, status="running")
    queued = f.job(project_id, status="queued")
    succeeded = f.job(project_id, status="succeeded", finished_at=f.NOW)
    insert(database, running, queued, succeeded)

    restarted = LocalContextBridge(core_settings)
    try:
        actor = Actor(kind="user", user_id=owner_id)
        interrupted = restarted.get_job(actor, running.id)
        assert interrupted.status == "failed"
        assert interrupted.error_code == "JOB_INTERRUPTED"
        assert interrupted.finished_at is not None

        # Jobs that were never running are left alone.
        assert restarted.get_job(actor, queued.id).status == "queued"
        assert restarted.get_job(actor, succeeded.id).status == "succeeded"
    finally:
        restarted.close()

    with database.transaction() as session:
        row = JobRepository(session).get(project_id, running.id)
        assert row is not None and row.status == "failed"
