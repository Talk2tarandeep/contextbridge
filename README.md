<img src="apps/web/public/brand/contextbridge-hero.png" alt="ContextBridge" width="220" />

# ContextBridge

> Move your work, not your explanation.

ContextBridge gives your AI coding agents a shared, versioned memory of a project — goals,
decisions, tasks, and failed approaches, as typed records instead of chat scrollback — so you can
switch between Claude, ChatGPT, Cursor, or any other tool without re-explaining everything, and so
what an agent believes about your project can be checked against what's actually in the repository.

**Status:** feature-complete. All 20 phases of [`docs/PLAN.md`](docs/PLAN.md) are done — MVP-1,
MVP-2, and Final Polish. See [ARCHITECTURE.md](ARCHITECTURE.md) for how it's built,
[MCP.md](MCP.md) for the MCP server, [API.md](API.md) for the REST surface, and
[SECURITY.md](SECURITY.md) for the threat model.

![SentinelPay project overview: quality score 82/100, Git panel with a real DONE_TASK_UNCOMMITTED finding](docs/screenshots/project-overview.png)

<details>
<summary>Demo walkthrough (GIF) — dashboard → overview → context → Git → handoffs</summary>

![Demo walkthrough of the seeded SentinelPay project](docs/screenshots/demo.gif)

</details>

## What it actually does

- **Structured context, not a document.** Tasks, decisions, failed attempts, bugs, tech stack,
  files, and notes are typed, versioned records — an agent (or the merge engine) can tell a status
  change from a new item from a genuine contradiction, because they're different things, not
  different paragraphs.
- **Git-verified.** What context claims (`this task is done`) is checked against what the
  repository actually contains (`backend/auth.py` still has uncommitted changes) — every read, not
  just at sync time. [ARCHITECTURE.md §5](ARCHITECTURE.md#5-git-verification).
- **A real merge engine**, not last-write-wins: a new import or agent edit is classified against
  the current state — new → auto-applied, touches something existing → held for review, an exact
  duplicate → skipped, a genuine contradiction (a "done" task reopened, a decision reversed) → a
  conflict a human resolves. [ARCHITECTURE.md §4](ARCHITECTURE.md#4-how-a-change-gets-from-a-chat-into-your-projects-memory).
- **Token-budgeted handoffs.** Ask for a handoff under a token budget and it's a real greedy
  packer — priority × recency ÷ cost — not truncation. On the seeded demo project this is a
  measured **38% smaller** handoff with nothing critical dropped (§12.4).
- **An MCP server** so Claude Code (or any MCP host) can read and write this context directly —
  12 tools, 6 resources, 2 prompts, every write still going through the same merge engine.
  [MCP.md](MCP.md).
- **Local-first by default.** Local mode is one user, one machine, SQLite, no account — sign in
  with a one-time link. Cloud mode is the same codebase, a second port implementation
  (`RemoteContextBridge`), and a real deployment (Docker + Render + Vercel).

## Screenshots

| | |
|---|---|
| ![Projects dashboard](docs/screenshots/dashboard.png) Dashboard — quality + compression at a glance | ![Context editor](docs/screenshots/project-context.png) Context — typed, versioned items |
| ![Git verification panel](docs/screenshots/project-git.png) Git — claims checked against reality | ![Version history](docs/screenshots/project-versions.png) Versions — full history, semantic diff, restore |
| ![Handoffs list with a real token count](docs/screenshots/project-handoffs.png) Handoffs — a real, measured token count per handoff | ![Landing page](docs/screenshots/landing.png) Landing page |

## Developer quickstart (macOS)

Prerequisites: Python 3.12 (`brew install python@3.12`), Node.js ≥ 22.12, Git. (Docker Desktop only
if you want the Postgres option below — SQLite is the default and needs nothing extra.)

```bash
git clone https://github.com/<you>/ContextBridge.git
cd ContextBridge
make setup      # .env, Python venv, web deps, git hooks
make seed       # seeds the SentinelPay demo project through the real import pipeline
make serve      # API on http://127.0.0.1:8787 — prints a one-time sign-in link, open it
make dev-web    # web app on http://localhost:5173 — run in a second terminal
```

That's the whole path from a clean checkout to a running app with real seeded data — **6 commands**,
verified from an actual fresh `git clone` while writing this document (the exact steps above, run
end to end: `make setup` → `make seed` → `make serve` → `make dev-web`, with the sign-in link and
both servers confirmed reachable over HTTP). `make help` lists everything else, including
`make check` (every check CI runs) and `make db-up` (Postgres 16 on 127.0.0.1:5433, if you'd rather
use that than SQLite — set `CB_DATABASE_URL` in `.env`).

Local data (the SQLite database and the signing secret) lives in `~/.contextbridge`, created with
private (0600) permissions.

## Measured metrics

Every number below is generated, not estimated — regenerate any of them with the command shown.

| Metric | Value | How to reproduce |
|---|---|---|
| Automated tests | **694** (640 Python + 54 web) | `make test` · `cd apps/web && npx vitest run` |
| Python line coverage | **88%** | `.venv/bin/python -m pytest --cov=packages/core/contextbridge_core --cov=apps/api/contextbridge_api --cov=cli/contextbridge_cli --cov=mcp-server/contextbridge_mcp` |
| Handoff token reduction (seeded demo) | **38%** (851 vs. 1,377 tokens, both `heuristic_v1`-estimated) | `make seed`, then open the project's Handoffs page, or `cb handoff --target chatgpt --project sentinelpay --budget 700` |
| REST surface | **57 paths, 70 operations** | `make openapi`, see [API.md](API.md) |
| Architecture decisions recorded | **15 ADRs** | [`docs/adr/`](docs/adr/) |
| Architecture contracts enforced | **3** (adapters may not import core internals; core layering; adapters are independent of each other) | `make imports` |

The heuristic token estimator (labelled `heuristic_v1` everywhere it's shown, never presented as
exact — ADR-011) is deliberately conservative rather than tuned to look good; see
[docs/research/assumptions.md](docs/research/assumptions.md) for the estimation method.

## Architecture

One shared interface, `ContextBridgePort`, with two implementations (`LocalContextBridge`,
in-process; `RemoteContextBridge`, HTTP) proven behaviorally identical by a shared contract test
suite (`tests/contract/`) — three thin adapters (REST, CLI, MCP) built on top, and all business
logic in one core package. Full detail: [ARCHITECTURE.md](ARCHITECTURE.md).

```mermaid
flowchart LR
    WEB["apps/web (React)"] --> API["apps/api (FastAPI)"]
    CLI["cli (cb)"] --> PORT["ContextBridgePort"]
    MCP["mcp-server"] --> PORT
    API --> PORT
    PORT --> CORE["packages/core/contextbridge_core\nschema → domain → infra → services"]
```

## Repository layout

| Path | What it is |
|---|---|
| `packages/core` | `contextbridge_core`: all business logic (schema, domain, services, infra) |
| `apps/api` | REST + WebSocket adapter (FastAPI), thin |
| `mcp-server` | MCP adapter (stdio), thin |
| `cli` | `cb` command line adapter, thin |
| `apps/web` | Dashboard: React, TypeScript, Vite, Tailwind, shadcn/ui |
| `tests` | Python tests and fixtures (`contract/`, `core/`, `api/`, `cli/`, `mcp/`, `domain/`, `db/`, `schema/`, `security/`) |
| `docs` | The locked plan, ADRs, and verified research |
| `demo/` | The SentinelPay transcripts `make seed` imports through the real pipeline |
| `docker/`, `render.yaml`, `apps/web/vercel.json` | Cloud-mode deployment artifacts |

Adapters may not import core internals, and adapters may not import each other; `make imports`
enforces both ([ADR-001](docs/adr/001-modular-monolith-and-port.md)).

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — how the system is put together, layer by layer.
- [API.md](API.md) — the REST surface, generated from the live OpenAPI schema.
- [MCP.md](MCP.md) — the MCP server: install, tools, resources, security, host compatibility.
- [SECURITY.md](SECURITY.md) — the threat model, control by control, residual risks named plainly.
- [CONTRIBUTING.md](CONTRIBUTING.md) — dev setup, conventions, and what a PR needs.
- [docs/PLAN.md](docs/PLAN.md) — the full, locked architecture spec (v2) this project is built from.
- [docs/adr/](docs/adr/) — the individual decisions behind it.

## What this project demonstrates

Built solo, phase by phase, each phase fully tested before the next started:

- A layered core (schema → domain → infra → services) with **architecture boundaries enforced by
  a linter, not just convention** — `make imports` fails the build on a violation.
- A merge/conflict-detection engine that classifies incoming changes against existing state by
  real rules (status-transition matrix, decision supersede/conflict, staleness, contradiction
  detection), not string diffing — exhaustively unit-tested against PLAN's own worked examples.
  [`docs/PLAN.md` §9](docs/PLAN.md).
- **One port, two proven-equivalent implementations** (local in-process, remote over HTTP),
  verified by a shared contract test suite rather than by hand — the same design AWS SDKs and
  ORMs use for swappable backends, here applied to an entire application's public interface.
- A **real, measured token-budget packer** for LLM context handoffs (greedy by
  `priority × recency ÷ cost`, costed against the exact rendered line) — not truncation, and not a
  number invented for a slide.
- An **MCP server integration-tested over real stdio** with the official SDK's own client, not an
  in-process shortcut — 12 tools, rate-limited, permission-scoped, every read redacted before it
  leaves the process.
- A **documented threat model** (12 rows, each with its control, its test, and its residual risk
  stated rather than hidden) and a security posture that's been red-teamed against itself: IDOR,
  CSRF, DNS rebinding, prompt injection, secret leakage, refresh-token replay.
- **Dual deployment modes on one codebase** — local SQLite with zero setup, or a hosted Postgres
  deployment (Docker, Render, Vercel) — sharing every line of business logic.
- 694 automated tests, 88% Python coverage, and a habit — visible throughout `CLAUDE.md`'s own
  phase-by-phase notes — of stating what's *not* yet verified (a manual MCP host trial, a
  Lighthouse audit, a Docker build in this sandbox) instead of claiming untested ground as done.

## License

[MIT](LICENSE).
