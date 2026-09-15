# REST API

The definitive, always-current source is the live OpenAPI schema:

- **Interactive docs**: `http://127.0.0.1:8787/api/v1/docs` (Swagger UI) while `make serve` is
  running.
- **Machine-readable schema**: [`apps/web/openapi.json`](apps/web/openapi.json), regenerated with
  `make openapi` (also regenerates the frontend's generated TypeScript client,
  `apps/web/src/api/schema.d.ts`, so the two can never drift apart).

This document is a human-readable index over that schema: **57 paths, 70 operations**, generated
2026-09-15 from `apps/web/openapi.json`. If a route below and the live schema ever disagree, the
schema is right — regenerate this table's source with `make openapi` and re-check.

## Authentication

Every route except `/health` and the `/auth/local/*` and `/auth/login`/`/auth/register` endpoints
requires one of:

- **Session cookie** (`cb_session`, httpOnly, `SameSite=Strict`) — what the web app uses after
  sign-in. Local mode: one 8-hour cookie from a one-time sign-in link
  (`GET /auth/local/callback`). Cloud mode: a 15-minute access token plus a rotating 7-day refresh
  token (`cb_refresh`, scoped to `/api/v1/auth`), from `POST /auth/login` or `/auth/register`.
- **Bearer API token** (`Authorization: Bearer cbt_...`) — what `cb`, the MCP server, and
  `RemoteContextBridge` use. Minted from a signed-in session with `POST /auth/tokens`, scoped to
  one project, with a permission ceiling (`read`, `propose`, `write`, or `admin` — an MCP-issued
  token can never hold `write`/`admin`, enforced by a database `CHECK` constraint). See
  [`apps/api/contextbridge_api/deps.py`](apps/api/contextbridge_api/deps.py)`::get_actor`.

A request presenting neither is `401 UNAUTHENTICATED`; a request whose actor lacks the required
role or permission for that action is `403`, or — for a project the actor cannot see at all — a
plain `404`, deliberately indistinguishable from "doesn't exist" (PLAN §18.4; verified by
`tests/security/test_idor_matrix.py` across every `GET /projects/{id}/...` route).

## Errors

Every error is `ContextBridgeError` mapped through one shared table
(`packages/core/contextbridge_core/errors.py::ERROR_SPECS`, PLAN §14.2): a stable `code`, an HTTP
status, a sanitized `message` safe to show a user, and (for the CLI) an exit code. No route
improvises its own error shape.

## WebSocket (not in the OpenAPI schema — it isn't a REST route)

`WS /api/v1/ws` — one connection per browser tab, authenticated with the same session cookie,
origin- and host-checked by hand in the handler (`apps/api/contextbridge_api/routers/ws.py`).
Subscribe to a project with `{"action": "subscribe", "project_id": "..."}` after connecting; you'll
receive `job.progress`, `job.done`, `context.version_created`, `git.synced`, and
`conflict.created` events for every project you're subscribed to and a member of. See
[ARCHITECTURE.md §7](ARCHITECTURE.md#7-real-time-updates).

## Routes by resource

Every `{project_id}`-scoped route enforces project membership first; the "Action" column is the
authorization floor from `AuthService.authorize()` (PLAN §18.4) — `READ` < `PROPOSE` < `WRITE` <
`ADMIN`.

### Auth (`/api/v1/auth`)

| Method | Path | What it does |
|---|---|---|
| GET | `/auth/local/callback` | Redeem a local-mode one-time sign-in link; sets the session cookie |
| POST | `/auth/local/exchange` | Same, for a non-browser client that can't follow a redirect |
| POST | `/auth/login` | Cloud-mode password sign-in |
| POST | `/auth/register` | Cloud-mode account creation, then signs in the same way login does |
| POST | `/auth/refresh` | Rotate the refresh token (reuse of an already-rotated token revokes the whole family — see [SECURITY.md](SECURITY.md)) |
| POST | `/auth/logout` | Revoke the current session/token family |
| GET | `/auth/me` | The signed-in user |
| GET/POST | `/auth/tokens` | List / mint a project-scoped API token |
| DELETE | `/auth/tokens/{token_id}` | Revoke a token |

### Projects (`/api/v1/projects`)

| Method | Path | Action | What it does |
|---|---|---|---|
| GET/POST | `/projects` | READ / WRITE | List the signed-in user's projects; create one (makes v1) |
| GET | `/projects/{id}` | READ | Project summary (includes quality snapshot, MCP auto-apply flag, published-handoff id) |
| DELETE | `/projects/{id}` | ADMIN | Permanently delete a project and everything under it (cascades) |
| PATCH | `/projects/{id}/mcp-auto-apply` | ADMIN | Toggle whether a clean `AUTO`-class MCP change auto-applies |
| GET | `/projects/{id}/audit` | ADMIN | The durable audit log (login, token, handoff, export, delete, `authz.denied`) |

### Context engine (`/api/v1/projects/{id}`)

| Method | Path | Action | What it does |
|---|---|---|---|
| GET | `/context` | READ | The live `ContextContent` plus live facts (Git state, quality, open conflicts) |
| POST | `/context/ops` | WRITE | Apply a batch of `ContextOp`s, optimistic-locked on `base_version` |
| GET | `/tasks`, `/decisions`, `/failures`, `/bugs`, `/notes`, `/tech`, `/files` | READ | Entity-shortcut list reads |
| POST | same, `.../{id}/archive` | WRITE | Entity-shortcut add / archive (thin wrappers over `context/ops`) |
| GET | `/versions` | READ | Every immutable version, newest first |
| GET | `/versions/{n}` | READ | One version's full content |
| POST | `/versions/{n}/restore` | WRITE | Restore to a prior version (as a new version — nothing is ever overwritten) |
| GET | `/diff?from=&to=` | READ | Field-level semantic diff between two versions |
| GET | `/changes?since=` | READ | What changed since a version, plus sessions started since then |
| GET | `/quality` | READ | The live, 6-7-dimension quality report with plain-language reasons |

### Import → proposal → apply (`/api/v1/projects/{id}`)

| Method | Path | Action | What it does |
|---|---|---|---|
| GET/POST | `/imports` | READ / PROPOSE | List imports; start one (chunk → scan → extract, as a background job) |
| POST | `/imports/package` | PROPOSE | Restore/migrate from a `.contextbridge.json` export (PLAN §7.7) — synchronous, ends in a proposal like any other import |
| GET | `/imports/{id}` | READ | One import's status and resulting proposal id |
| GET | `/jobs/{id}` | READ | Poll a background job (import or otherwise) |
| GET | `/proposals/{id}` | READ | The classified changes (AUTO / REVIEW / CONFLICT / QUARANTINE) |
| POST | `/proposals/{id}/apply` | WRITE | Apply selected changes + conflict choices in one version |
| POST | `/proposals/{id}/reject` | PROPOSE | Discard a proposal without applying anything |

### Conflicts (`/api/v1/projects/{id}/conflicts`)

| Method | Path | Action | What it does |
|---|---|---|---|
| GET | `/conflicts` | READ | Unresolved conflicts (a status transition, decision reversal, or contradiction a human must decide) |
| POST | `/conflicts/{id}/resolve` | WRITE | `keep_existing` / `accept_incoming` / `custom` — auto-dismissed as `OBSOLETE` if the head has since moved past the conflicting value |

### Handoffs (`/api/v1/projects/{id}`)

| Method | Path | Action | What it does |
|---|---|---|---|
| POST | `/handoffs/validate` | READ | Run the 10 §12.3 checks without creating anything |
| GET/POST | `/handoffs` | READ / WRITE | List stored handoffs; create one (optionally budgeted — see [ARCHITECTURE.md §6](ARCHITECTURE.md#6-handoffs-and-the-quality-score)) |
| GET | `/handoffs/{id}` | READ | One stored handoff |
| GET | `/handoffs/{id}/download` | READ | The raw rendered text |
| POST | `/handoffs/{id}/publish` | ADMIN | Publish for MCP (`contextbridge://project/handoff/latest`) |
| DELETE | `/handoffs/publish` | ADMIN | Unpublish |
| GET | `/export` | READ | Build a `.contextbridge.json` package live, without storing a `Handoff` row |

### Git (`/api/v1/projects/{id}/git`)

| Method | Path | Action | What it does |
|---|---|---|---|
| GET | `/git` | READ | Live Git state + findings (recomputed on every read, never frozen) |
| POST | `/git/sync` | WRITE | Local mode only — server runs `git` against `project.repo_path` (rate-limited: 1 per 10s) |
| POST | `/git/snapshots` | WRITE | Cloud mode — accepts a `GitSnapshotUpload` the CLI collected locally; server computes findings itself, never trusts uploaded ones |

### Sessions (`/api/v1/projects/{id}/sessions`)

| Method | Path | Action | What it does |
|---|---|---|---|
| GET/POST | `/sessions` | READ / WRITE | List; start a session (agent kind, label) |
| PATCH | `/sessions/{id}` | WRITE | End a session (`ended_at`, `conversation_ended_at` for the staleness rule) |

### Misc

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Liveness, no auth required |

## Generating a client

`GET /api/v1/openapi.json` (or the checked-in `apps/web/openapi.json`) is a standard OpenAPI 3.1
document — point any generator at it. The frontend's own client is generated with
[`openapi-typescript`](https://openapi-ts.dev) (`make openapi`), never written by hand.
