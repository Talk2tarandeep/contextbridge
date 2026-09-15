# Architecture

This is a tour of how ContextBridge is put together. The locked, detailed spec is
[`docs/PLAN.md`](docs/PLAN.md) (architecture v2) and the individual decisions are in
[`docs/adr/`](docs/adr/) (ADR-001…015) — this document summarizes both for a reader who wants the
shape of the system before diving into either.

## 1. The core idea: one port, several thin adapters

ContextBridge is a modular monolith. All business logic — schema, domain rules, services,
persistence — lives in one Python package, `packages/core/contextbridge_core`. Three adapters
(`apps/api`, `cli`, `mcp-server`) each expose that logic over a different transport, and a fourth,
`apps/web`, is a browser client of the REST adapter. None of the adapters contain business logic of
their own; each is a translation layer between its transport (HTTP, a Typer CLI, MCP stdio) and one
shared interface: `ContextBridgePort` ([`packages/core/contextbridge_core/port.py`](packages/core/contextbridge_core/port.py)).

```mermaid
flowchart TB
    subgraph Adapters["Adapters (thin — no business logic)"]
        API["apps/api\nFastAPI REST"]
        CLI["cli\n`cb` (Typer)"]
        MCP["mcp-server\nMCP stdio"]
        WEB["apps/web\nReact SPA"]
    end
    subgraph Core["packages/core/contextbridge_core"]
        PORT["ContextBridgePort\n(one Protocol)"]
        SVC["services/\n(business rules, transactions)"]
        INFRA["infra/\n(db, git, llm, security)"]
        DOMAIN["domain/\n(pure functions)"]
        SCHEMA["schema/\n(Pydantic models)"]
    end
    WEB -->|HTTP + cookie| API
    API --> PORT
    CLI --> PORT
    MCP --> PORT
    PORT -.implemented by.-> LOCAL["LocalContextBridge\n(in-process)"]
    PORT -.implemented by.-> REMOTE["RemoteContextBridge\n(HTTP client)"]
    LOCAL --> SVC
    REMOTE -->|HTTP + bearer token| API
    SVC --> INFRA
    SVC --> DOMAIN
    INFRA --> DOMAIN
    DOMAIN --> SCHEMA
```

`ContextBridgePort` has two implementations (ADR-001, PLAN §4.3):

- **`LocalContextBridge`** — calls the core services directly, in-process. Used by `apps/api` (one
  instance per server process), by `cb` in local mode, and by the MCP server in local mode.
- **`RemoteContextBridge`** ([`packages/core/contextbridge_core/remote.py`](packages/core/contextbridge_core/remote.py))
  — an HTTP client that serializes every port method into a REST call authenticated with a bearer
  API token, and parses the response back into the exact same DTOs `LocalContextBridge` returns.
  Used by `cb`/MCP in cloud mode, where the CLI runs on a different machine than the server.

Both implementations are proven behaviorally identical by one **shared contract test suite**
(`tests/contract/`), not by inspection: the same test bodies run twice, once against each
implementation, over projects, the context engine, sessions, imports, handoffs, conflicts, and Git
(`tests/contract/test_contract.py`). `RemoteContextBridge` is exercised through
`httpx.ASGITransport`/Starlette's `TestClient`, so this needs no real server or network I/O — see
`tests/contract/conftest.py`.

## 2. Layering inside the core

```mermaid
flowchart LR
    services --> infra --> domain --> schema
```

- **`schema/`** — every data shape is a Pydantic model: request/response DTOs, the canonical
  `ContextContent` (the versioned project-knowledge document itself), operations, errors. This is
  the layer every other layer imports.
- **`domain/`** — pure functions with no I/O: `merge/` (classification rules), `diff.py`
  (semantic diff), `chunk.py`/`heuristic_extract.py`/`injection.py` (extraction), `quality.py`
  (the quality score), `handoff.py` (rendering and budget selection), `redact.py`, `git_findings.py`.
  Pure functions are exhaustively unit-tested (`tests/domain/`, 13 files) without a database.
- **`infra/`** — the only layer that talks to the outside world: `db/` (SQLAlchemy models,
  repositories, migrations), `git.py` (the sandboxed `GitRunner`), `llm/` (heuristic, Anthropic,
  and OpenAI-compatible extraction providers), `security.py`, `ratelimit.py`. Infra satisfies
  service-defined `Protocol`s (`services/interfaces.py`) structurally — it never imports
  `services`.
- **`services/`** — the transaction boundary and the only place `authorize()` is called.
  `ContextService`, `ImportService`, `HandoffService`, `GitService`, `AuthService`,
  `ConflictService` each own one `Database.transaction()` per write, and are the only code that
  constructs a `LocalContextBridge`'s public methods around.

This ordering (services → infra → domain → schema, adapters → only `port`/`schema`/`errors`/
`settings`/`observability`/`local`/`credentials`) is not just convention: `make imports`
(import-linter) fails the build if any module imports "up" the stack, or if one adapter imports
another adapter's code. The two adapter-shared exceptions —
[`packages/core/contextbridge_core/credentials.py`](packages/core/contextbridge_core/credentials.py)
(token storage) and
[`packages/core/contextbridge_core/git_snapshot.py`](packages/core/contextbridge_core/git_snapshot.py)
(cloud-mode Git collection) — live at the top of `contextbridge_core`, next to `port.py` and
`local.py`, specifically so both `cli` and `mcp-server` can import them without importing each
other.

## 3. Data model

The canonical unit is `ContextContent` ([`schema/content.py`](packages/core/contextbridge_core/schema/content.py)):
one project's tasks, decisions, failed attempts, bugs, tech stack, files, notes (requirements/
constraints/current-state/next-actions/preferences), architecture, and environment, as typed items
— not free text. Every write goes through exactly one function, `ContextService.commit`
(PLAN §10.2), which:

1. Applies a list of `ContextOp`s ([`schema/ops.py`](packages/core/contextbridge_core/schema/ops.py))
   to the current head content (`domain/ops.py::apply_ops`, pure).
2. Computes the new content's hash and quality score, and writes one new, immutable
   `context_versions` row (optimistic locking on `base_version` — a stale write is rejected, never
   silently overwritten).
3. Publishes a `context.version_created` event (§8 below).

Every other write path — manual edits, `cb edit`, restore, applying a proposal, resolving a
conflict — is ops fed through this same function, which is what keeps invariant I1 ("the live
tables and the version snapshots can never drift apart," PLAN §6.9) true by construction rather
than by convention; `tests/db/test_migrations.py` and a property test both hold it to that.

Postgres and SQLite are both first-class (ADR-002): SQLite locally (`~/.contextbridge`, created
with private permissions), Postgres in cloud mode or for local integration testing
(`make test-postgres`). The same Alembic migrations and the same repository code run against both.

## 4. How a change gets from a chat into your project's memory

PLAN §9 in full; the short version:

1. A transcript (or an MCP `save_context` call, or a `.contextbridge.json` package) goes through
   `ImportService.start_import`, which chunks it, scans for prompt injection, and runs it through
   a provider (`HeuristicProvider` by default — free, offline, regex/keyword-based; `Anthropic`/
   `OpenAICompatible` opt-in, only after a one-time consent notice) as a background job.
2. Extracted candidates are classified by `domain/merge` against the current head content: new →
   `AUTO`, touches an existing item → `REVIEW`, exact duplicate → `SKIP` (+ enrichment),
   injection/secret-flagged → `QUARANTINE`, a genuine contradiction (task un-done, decision
   reversed, tech contradicts decision) → `CONFLICT`. This one classifier is reused by every write
   path — import, MCP `update_context`, `cb edit` — so an agent's direct edit is held to the exact
   same "don't silently overwrite a decision" rule an import is.
3. A human (or, for a clean `AUTO` change with `mcp_auto_apply` turned on, the system) reviews and
   applies a `Proposal`, which becomes `ContextOp`s committed through `ContextService.commit`.

## 5. Git verification

PLAN §11. ContextBridge's context is a claim about your project; Git is checked against reality.
`GitRunner` ([`infra/git.py`](packages/core/contextbridge_core/infra/git.py)) is the *only* code
that ever shells out to `git` — no shell, a fixed allowlist of command templates, every call
neutralizes the repo's own config (hooks, fsmonitor, external diff/textconv), and paths under
`~/.contextbridge` are refused. `domain/git_findings.py` then computes findings (a "done" task
whose files are still uncommitted, untracked files nothing in context mentions, a branch change, a
commit that looks related to an open task by fuzzy title match, and more) purely from
`(git facts, current content)` — recomputed live on every read, never frozen at sync time.

In **cloud mode**, the server never runs Git at all (PLAN §11.2, R3 — a cloud server has no access
to a laptop's filesystem): `cb git sync` collects a snapshot locally with the same `GitRunner` and
uploads it (`GitSnapshotUpload`, no `findings` field) to `POST /projects/{id}/git/snapshots`; the
server always computes findings itself from the uploaded facts, and never reads `project.repo_path`
for that path (`tests/api/test_git.py::test_snapshot_upload_ignores_repo_path_even_when_one_is_set`).
`GitService.sync` itself refuses outright when running in cloud mode
(`test_cloud_mode_refuses_to_run_git_server_side_but_still_accepts_uploads`).

## 6. Handoffs and the quality score

A **handoff** (PLAN §12) is a rendered snapshot of context for a specific target (Claude, ChatGPT,
Gemini, Cursor, or a generic Markdown fallback) — the thing you actually paste into the next
session. `domain/handoff.py::render` produces target-specific text (XML for Claude, Markdown for
the rest) from the same underlying section data, so every renderer cites the same item ids.
`validate` runs 10 checks (stale sync, unresolved conflicts, budget too small, and more) before a
handoff is created; warnings can be overridden, a blocking failure cannot.

Given a `budget_tokens`, `select_for_budget` (§12.4) is a real token-budget packer: everything
`critical` or marked "don't repeat," every open conflict, and every Git warning/error finding is
always kept; the rest is filled greedily by `priority × recency ÷ token_cost`, costed against the
*exact* wrapped line each renderer emits. Left-out items are counted, never silently dropped. This
is why the seeded demo's handoff is a genuine, measured compression rather than a 1:1 render — see
the README's metrics section.

The **quality score** (PLAN §13, `domain/quality.py`) scores six-to-seven dimensions of a project's
own context (goal clarity, current state, tasks, next action, decisions, failure memory, and — when
a repo is linked — Git consistency), each with plain-language `reasons`, then subtracts live
penalties for unresolved conflicts and a stale pending proposal. It's a report on how *usable* the
context itself is, not a proxy for anything else.

## 7. Real-time updates

`WS /api/v1/ws` (PLAN §17): one connection per browser tab, authenticated with the same session
cookie every REST route uses, subscribing to a project by message (not a URL parameter) so
membership is re-checked on every subscribe. Five events —`job.progress`, `job.done`,
`context.version_created`, `git.synced`, `conflict.created` — are published by the core through an
injected `EventPublisher` Protocol
([`services/interfaces.py`](packages/core/contextbridge_core/services/interfaces.py)); every
adapter except `apps/api` gets a no-op `NullEventPublisher`, so the core itself stays fully
transport-agnostic (the CLI and MCP server have no concept of a socket). The frontend
(`apps/web/src/api/ws.ts`) reconnects with exponential backoff and falls back to a slow poll while
disconnected.

## 8. Security

Full detail, including the threat table and residual risks, is [SECURITY.md](SECURITY.md). In
outline: every project-scoped service call goes through one `authorize()` choke point (role ×
token-permission × requested action), enforced at the query layer with `project_id` filtering and
tested exhaustively (`tests/core/test_errors_and_authz.py`, `tests/security/test_idor_matrix.py`);
every string is size- and depth-limited and redacted before storage and again before render
(`domain/redact.py`); the local server binds to `127.0.0.1` only; cloud mode refuses to start with
debug on, insecure cookies, or a non-HTTPS public URL
(`apps/api/contextbridge_api/manage.py::validate_production_settings`).

## 9. Deployment modes

PLAN §4.5. **Local mode** (`CB_MODE=local`, the default): one user, one machine, SQLite, a
one-time sign-in link instead of a password, `cb`/MCP talk to the API in-process via
`LocalContextBridge` with no network hop at all. **Cloud mode** (`CB_MODE=cloud`): a hosted API
(`docker/api.Dockerfile`, deployable via `render.yaml`) backed by Postgres, password + refresh-token
auth, and a statically-hosted SPA (`apps/web/vercel.json`); `cb`/MCP on a developer's own machine
talk to it through `RemoteContextBridge` over a bearer token. The one deliberately unbuilt piece —
an MCP-over-Streamable-HTTP endpoint mounted on the API server — is called out in CLAUDE.md's Phase
19 paragraph rather than built halfway; nothing in the shipped acceptance criteria needs it.

## Where to go next

- [API.md](API.md) — the REST surface, generated from the live OpenAPI schema.
- [MCP.md](MCP.md) — the MCP server: tools, resources, prompts, host compatibility.
- [SECURITY.md](SECURITY.md) — the threat model, control by control.
- [docs/PLAN.md](docs/PLAN.md) — the full, locked spec this document summarizes.
- [docs/adr/](docs/adr/) — the individual decisions (ADR-001…015).
