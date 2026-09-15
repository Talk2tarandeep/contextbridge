"""``cb``'s mode-aware bridge construction (PLAN §19 Phase 19): local mode still builds an
in-process ``LocalContextBridge``; cloud mode builds a ``RemoteContextBridge`` from
``CONTEXTBRIDGE_API_URL``/``CONTEXTBRIDGE_API_TOKEN``, or refuses clearly if either is missing.
"""

import pytest

from contextbridge_cli.binding import open_bridge, owner_actor
from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.remote import RemoteContextBridge
from contextbridge_core.settings import CoreSettings


def test_local_mode_builds_a_local_context_bridge(cli_env: object) -> None:
    with open_bridge(CoreSettings(mode="local")) as bridge:  # type: ignore[call-arg]
        assert isinstance(bridge, LocalContextBridge)
        actor = owner_actor(bridge)
        assert actor.user_id is not None


def test_cloud_mode_without_credentials_refuses_clearly(
    monkeypatch: pytest.MonkeyPatch, cli_env: object
) -> None:
    monkeypatch.delenv("CONTEXTBRIDGE_API_URL", raising=False)
    monkeypatch.delenv("CONTEXTBRIDGE_API_TOKEN", raising=False)
    with (
        pytest.raises(ContextBridgeError, match="CONTEXTBRIDGE_API_URL"),
        open_bridge(CoreSettings(mode="cloud", jwt_secret="s" * 32)),  # type: ignore[call-arg]
    ):
        pass


def test_cloud_mode_with_credentials_builds_a_remote_context_bridge(
    monkeypatch: pytest.MonkeyPatch, cli_env: object
) -> None:
    monkeypatch.setenv("CONTEXTBRIDGE_API_URL", "https://api.example.com")
    monkeypatch.setenv("CONTEXTBRIDGE_API_TOKEN", "cbt_faketoken")
    with open_bridge(CoreSettings(mode="cloud", jwt_secret="s" * 32)) as bridge:  # type: ignore[call-arg]
        assert isinstance(bridge, RemoteContextBridge)
        actor = owner_actor(bridge)
        assert actor.user_id is not None  # a placeholder RemoteContextBridge never reads
