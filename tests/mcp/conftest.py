"""Fixtures for MCP server integration tests: seed a real project + token, then spawn the real
``contextbridge-mcp`` process and drive it with the MCP SDK's stdio client (PLAN §19 Phase 13
acceptance (1): "Integration tests using the SDK's client over stdio call every tool.").
"""

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from contextbridge_core import credentials
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.project import ProjectCreateRequest
from contextbridge_core.schema.tokens import TokenCreateRequest


def seed_mcp_project(
    bridge: LocalContextBridge, *, slug: str, permission: str = "propose", goal: str = "Ship it."
) -> str:
    """Creates a project owned by the local owner, mints an MCP token scoped to it, and writes
    the token into ``bridge``'s own ``data_dir``/credentials.toml. Returns the project id."""
    owner = bridge.ensure_local_owner()
    actor = Actor(kind="user", user_id=owner.id)
    project = bridge.create_project(actor, ProjectCreateRequest(name=slug, slug=slug, goal=goal))
    created = bridge.create_token(
        actor,
        TokenCreateRequest(
            name="test", client_kind="mcp", scope_project_id=project.id, permission=permission
        ),
    )
    credentials.write_token(bridge.settings.data_dir, project.id, created.token)
    return project.id


@asynccontextmanager
async def mcp_session(
    *, data_dir: str, database_url: str, slug: str, extra_env: dict[str, str] | None = None
) -> AsyncIterator[ClientSession]:
    """Spawns the real ``contextbridge-mcp`` entry point as a subprocess bound to ``slug``, and
    yields an initialized SDK client session talking to it over stdio."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "CB_DATA_DIR": data_dir,
        "CB_DATABASE_URL": database_url,
        **(extra_env or {}),
    }
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "contextbridge_mcp", "--project", slug],
        env=env,
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield session
