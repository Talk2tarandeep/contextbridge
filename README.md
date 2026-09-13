# ContextBridge

> Move your work, not your explanation.

ContextBridge gives your AI agents a shared, versioned memory of your project, so you can switch
between AI tools without starting over.

**Status:** under active development. Phase 2 of 20 (repository and toolchain). The full README
arrives in Phase 20; the architecture is in [docs/PLAN.md](docs/PLAN.md).

## Developer quickstart (macOS)

Prerequisites: Python 3.12 (`brew install python@3.12`), Node.js ≥ 22.12, Docker Desktop, Git.

```bash
make setup      # .env with a random DB password, Python venv, web deps, git hooks
make check      # lint, types, architecture contracts, tests, web build, secret scan
make db-up      # local PostgreSQL 16 on 127.0.0.1:5433 (waits until healthy)
make serve      # API on http://127.0.0.1:8787; prints a one-time sign-in link
make dev-web    # web app on http://localhost:5173
make help       # every command
```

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
