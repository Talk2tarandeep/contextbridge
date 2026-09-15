"""``RemoteContextBridge`` methods that raise deliberately rather than pretending to work (module
docstring in ``contextbridge_core/remote.py``): browser-session concepts, and the two MCP-only
port methods cloud mode's MCP transport never reaches through this class."""

import pytest

from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.remote import RemoteContextBridge
from contextbridge_core.schema.auth import Actor, RequestContext

ACTOR = Actor(kind="user", user_id="usr_" + "0" * 26)


def test_local_sign_in_methods_are_not_supported(remote_bridge: RemoteContextBridge) -> None:
    with pytest.raises(ContextBridgeError):
        remote_bridge.ensure_local_owner()
    with pytest.raises(ContextBridgeError):
        remote_bridge.issue_login_link()
    with pytest.raises(ContextBridgeError):
        remote_bridge.exchange_login_code("code", RequestContext(request_id="req_x"))


def test_password_session_methods_are_not_supported(remote_bridge: RemoteContextBridge) -> None:
    with pytest.raises(ContextBridgeError):
        remote_bridge.create_user(email="a@b.com", password="x", display_name="A")
    with pytest.raises(ContextBridgeError):
        remote_bridge.login_with_password("a@b.com", "x", RequestContext(request_id="req_x"))
    with pytest.raises(ContextBridgeError):
        remote_bridge.refresh_session("cbr_x", RequestContext(request_id="req_x"))
    with pytest.raises(ContextBridgeError):
        remote_bridge.logout("cbr_x")
    with pytest.raises(ContextBridgeError):
        remote_bridge.authenticate_session("cb_x")
    with pytest.raises(ContextBridgeError):
        remote_bridge.authenticate_token("cbt_x")


def test_mcp_only_methods_are_not_supported(remote_bridge: RemoteContextBridge) -> None:
    # Both stubs raise before ever inspecting their `request` argument, so a placeholder is fine.
    with pytest.raises(ContextBridgeError):
        remote_bridge.update_context_from_agent(ACTOR, "prj_x", None)  # type: ignore[arg-type]
    with pytest.raises(ContextBridgeError):
        remote_bridge.apply_auto_changes(ACTOR, "prj_x", "prp_x")
    with pytest.raises(ContextBridgeError):
        remote_bridge.render_context(ACTOR, "prj_x", target="claude", budget_tokens=None)
