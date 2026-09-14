"""Phase 6 acceptance (2) (PLAN §19): a recorded integration test against a real LLM provider,
skipped in CI without a key. Run locally with ``ANTHROPIC_API_KEY`` or ``OPENAI_API_KEY`` set.
"""

import os

import pytest
from fastapi.testclient import TestClient

from contextbridge_core.local import LocalContextBridge
from tests.api.conftest import sign_in
from tests.api.test_imports import create_project, start_import, wait_for_job

HAS_KEY = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY"))

FREE_FORM_CHAT = """
User: I think we should use PostgreSQL for the main database, it gives us strong consistency
for the payment ledger.

Assistant: Sounds good. I've set up the FastAPI project skeleton and started on JWT auth
middleware. Still need to write the integration tests for it next.

User: We tried polling the payment gateway every 5 seconds but that was too slow and wasted a
lot of requests, so let's not do that again.
"""


@pytest.mark.skipif(not HAS_KEY, reason="ANTHROPIC_API_KEY or OPENAI_API_KEY not set")
def test_a_real_provider_produces_a_valid_proposal_on_a_free_form_chat(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    provider = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "openai_compatible"

    started = start_import(
        client, project["id"], raw_text=FREE_FORM_CHAT, provider=provider, consent=True
    )
    assert started.status_code == 201, started.text
    job = wait_for_job(client, started.json()["job_id"], timeout=60.0)
    assert job["status"] == "succeeded", job

    proposal = client.get(f"/api/v1/projects/{project['id']}/proposals/{job['result_ref']}").json()
    assert proposal["changes"], "expected the real provider to extract at least one candidate"
