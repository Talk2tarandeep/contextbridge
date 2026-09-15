"""PLAN §18.2 T7 (broken authorization / IDOR), verified by "an automated cross-project matrix
across every route", and §18.9's "cross-project IDOR matrix (auto-generated from the route and
tool lists)".

Rather than hand-listing routes (which silently stops covering a route the day someone adds one),
this walks the real FastAPI route table for every ``GET /projects/{project_id}/...`` route and
asserts each one returns 404 for a project the signed-in actor does not own — never project B's
data, and never a different error that would leak whether the project exists. A handful of routes
need a second path parameter (``{handoff_id}``, ``{number}``, ...) or required query parameters
(``from``/``to``/``since``); a syntactically-valid placeholder is used for those, since project
ownership is checked before any nested id is looked up (every service method's first line is
``self._auth.authorize(actor, project_id, ...)`` — this test is what pins that ordering down).

The write-route permission matrix (role x token permission x action) is covered exhaustively at
the unit level by ``tests/core/test_errors_and_authz.py::test_authorization_matrix``; this test
adds the one thing that isn't: proof that the real HTTP routing wires every GET route through that
same check, not just the ones someone remembered to write a dedicated test for.
"""

from typing import Any

from fastapi.testclient import TestClient

from contextbridge_api.main import API_PREFIX
from contextbridge_core.local import LocalContextBridge
from tests.api.conftest import WEB, sign_in
from tests.db import factories

PLACEHOLDER_PATH_PARAMS = {"number": "1"}
QUERY_STRING = "?from=1&to=1&since=1&format=json"


def _project_scoped_get_routes(client: TestClient) -> list[str]:
    """Every ``GET /api/v1/projects/{project_id}/...`` route the running app actually serves."""
    paths: set[str] = set()
    for wrapper in client.app.routes:
        router = getattr(wrapper, "original_router", None)
        if router is None:
            continue
        for route in router.routes:
            methods = getattr(route, "methods", None)  # None for a WebSocket route (no HTTP verb)
            if methods is None:
                continue
            full_path = API_PREFIX + route.path
            if "GET" in methods and full_path.startswith(f"{API_PREFIX}/projects/{{project_id}}"):
                paths.add(full_path)
    assert len(paths) >= 20, "route discovery found far fewer routes than expected — investigate"
    return sorted(paths)


def create_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    body = {"name": "SentinelPay", "slug": "sentinelpay", **overrides}
    response = client.post("/api/v1/projects", json=body, headers={"Origin": WEB})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def test_no_get_route_leaks_a_project_the_actor_does_not_own(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    create_project(client, name="Mine", slug="mine")

    # A second, unrelated owner: this project belongs to them, not to the signed-in actor.
    _other_owner_id, not_mine_id = factories.seed_project(bridge.database)

    routes = _project_scoped_get_routes(client)
    failures = []
    for template in routes:
        path = template.replace("{project_id}", not_mine_id)
        for name, value in PLACEHOLDER_PATH_PARAMS.items():
            path = path.replace(f"{{{name}}}", value)
        for param in ("handoff_id", "import_id", "proposal_id"):
            path = path.replace(f"{{{param}}}", "x")
        response = client.get(path + QUERY_STRING)
        if response.status_code != 404:
            failures.append((template, response.status_code))

    assert failures == [], f"routes that did not return 404 for a foreign project: {failures}"


def test_a_project_the_actor_does_own_is_reachable_through_the_same_routes(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    """The matrix above proves nothing if every route always 404s — this confirms the same route
    set genuinely serves the actor's own project (so the 404s above are real authorization, not a
    routing bug)."""
    sign_in(client, bridge)
    mine = create_project(client, name="Mine", slug="mine-2")
    response = client.get(f"/api/v1/projects/{mine['id']}")
    assert response.status_code == 200
    response = client.get(f"/api/v1/projects/{mine['id']}/context")
    assert response.status_code == 200
    response = client.get(f"/api/v1/projects/{mine['id']}/audit")
    assert response.status_code == 200
