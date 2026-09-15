"""Fixtures for the contract test suite (PLAN §19 Phase 19 acceptance 1): the same test body runs
against ``LocalContextBridge`` and ``RemoteContextBridge`` in turn, parametrized by
``contract_bridge``, so a real behavioral difference between the two is a test failure rather than
something either implementation can silently drift into.

``RemoteContextBridge`` here is backed by ``httpx``'s ASGI transport pointed straight at the same
``LocalContextBridge`` the "local" case uses directly — no real network I/O, no separate process,
exactly how ``TestClient`` already works for every other API test in this repo (Starlette's
``TestClient`` *is* an ``httpx.Client`` subclass, and ``RemoteContextBridge`` accepts any
``httpx.Client``).
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.remote import RemoteContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.tokens import TokenCreateRequest

BASE = "http://127.0.0.1:8787"


@dataclass(frozen=True)
class ContractBridge:
    """``actor`` is only meaningful for the local case: ``RemoteContextBridge`` ignores whatever
    ``Actor`` a caller passes in (every REST route resolves the real one from the bearer token),
    so the remote case's ``actor`` is a harmless, never-consulted placeholder — passed anyway
    because ``ContextBridgePort`` methods require one positionally."""

    port: ContextBridgePort
    actor: Actor
    label: str


@pytest.fixture
def local_owner_actor(bridge: LocalContextBridge) -> Actor:
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)


@pytest.fixture
def remote_bridge(
    bridge: LocalContextBridge, local_owner_actor: Actor
) -> Iterator[RemoteContextBridge]:
    app = create_app(api_settings=ApiSettings(_env_file=None), port=bridge)  # type: ignore[call-arg]
    client = TestClient(app, base_url=BASE, raise_server_exceptions=False, follow_redirects=False)
    # An unscoped, admin-permission token: the same shape a human would mint from the web UI
    # (POST /auth/tokens) for a CLI to use in cloud mode — not scoped to one project, since this
    # suite exercises project creation itself.
    created = bridge.create_token(
        local_owner_actor,
        TokenCreateRequest(name="contract-tests", client_kind="cli", permission="admin"),
    )
    instance = RemoteContextBridge(base_url=BASE, token=created.token, client=client)
    yield instance
    instance.close()


@pytest.fixture(params=["local", "remote"])
def contract_bridge(
    request: pytest.FixtureRequest,
    bridge: LocalContextBridge,
    remote_bridge: RemoteContextBridge,
    local_owner_actor: Actor,
) -> ContractBridge:
    if request.param == "local":
        return ContractBridge(port=bridge, actor=local_owner_actor, label="local")
    placeholder = Actor(kind="user", user_id="usr_" + "0" * 26)
    return ContractBridge(port=remote_bridge, actor=placeholder, label="remote")


def strip(fields: set[str], data: dict[str, Any]) -> dict[str, Any]:
    """Drop keys that are expected to legitimately differ between the two backends (ids,
    timestamps, and the Git ``origin`` field, PLAN §11.2) before comparing two response bodies."""
    return {k: v for k, v in data.items() if k not in fields}
