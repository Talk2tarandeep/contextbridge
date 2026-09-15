# ContextBridge

> Move your work, not your explanation.

ContextBridge gives your AI agents a shared, versioned memory of your project, so you can switch
between AI tools without starting over.

**Status:** under active development. Phases 1–19 of 20 are done (architecture, toolchain, secure
backend, database, context engine, extraction pipeline, semantic diff and restore, handoff v1,
frontend MVP-1, Git verification, full merge rules and conflict detection, compression and the
quality score, an MCP server, the `cb` CLI, frontend MVP-2, auth/security hardening, real-time
WebSockets, a demo seed with UI polish, and cloud-mode deployment) — **MVP-1 and MVP-2 are both
complete**; Final Polish is nearly done. See [MCP.md](MCP.md) for the MCP server and
[SECURITY.md](SECURITY.md) for the threat model. The full README arrives in Phase 20; the
architecture is in [docs/PLAN.md](docs/PLAN.md).

## Developer quickstart (macOS)

Prerequisites: Python 3.12 (`brew install python@3.12`), Node.js ≥ 22.12, Docker Desktop, Git.

```bash
make setup      # .env with a random DB password, Python venv, web deps, git hooks
make check      # lint, types, architecture contracts, tests, web build, secret scan
make db-up      # local PostgreSQL 16 on 127.0.0.1:5433 (waits until healthy)
make serve      # API on http://127.0.0.1:8787; prints a one-time sign-in link
make login-link # a new sign-in link, while the server keeps running
make dev-web    # web app on http://localhost:5173
make help       # every command
```

Local data (the SQLite database and the signing secret) lives in `~/.contextbridge`, created with
private permissions. To use the Docker Postgres instead, set `CB_DATABASE_URL` in `.env`.

## Repository layout

| Path | What it is |
|---|---|
| `packages/core` | `contextbridge_core`: all business logic (schema, domain, services, infra) |
| `apps/api` | REST adapter (FastAPI), thin |
| `mcp-server` | MCP adapter, thin |
| `cli` | `cb` command line adapter, thin |
| `apps/web` | Dashboard: React, TypeScript, Vite, Tailwind, shadcn/ui |
| `tests` | Python tests and fixtures |
| `docs` | Plan, ADRs, research |

Adapters may not import core internals; `make imports` enforces this
([ADR-001](docs/adr/001-modular-monolith-and-port.md)).
