# ContextBridge: notes for Claude

ContextBridge is a local-first, versioned project-knowledge store for AI-assisted development
("Move your work, not your explanation"). It is a portfolio project built phase by phase.

## Source of truth
- Plan: `docs/PLAN.md` (architecture v2, **locked**; §25 lists the Phase 1 amendments and wins
  over earlier sections). Phase list and acceptance criteria: §19.
- Decisions: `docs/adr/` (ADR-001…014). Changing §6 DB, §7 schema, §9 merge or §15 MCP needs a new ADR.
- Verified research: `docs/research/landscape.md`, `docs/research/assumptions.md`.

## Status
- Done: Phase 1 (schema as code), Phase 2 (toolchain), Phase 3 (backend foundation + security).
- **Next: Phase 4, database, models, migrations** (SQLAlchemy 2 + Alembic, SQLite and Postgres,
  all §6 tables, constraints, composite FKs, `PRAGMA foreign_keys=ON`). Phase 4 also replaces the
  in-memory auth stores in `contextbridge_core/infra/memory.py` with DB repositories that have
  the same methods, and adds a `manage login-link` command.

## Commands (macOS, zsh)
`make setup` · `make check` (everything CI runs) · `make test` · `make serve` (API on
127.0.0.1:8787, prints a one-time sign-in link) · `make dev-web` (5173) · `make db-up`
(Postgres 16 on 127.0.0.1:5433) · `make lock` (re-pin Python deps) · `make help`.

## Architecture rules (enforced by `make imports`)
- All business logic lives in `packages/core/contextbridge_core` (schema, domain, services, infra).
- Adapters (`apps/api`, `mcp-server`, `cli`) import only `port`, `schema`, `errors`, `settings`,
  `observability`, `local`, and never domain/services/infra/ids directly.
- Core layering: services > infra > domain > schema. Services define interfaces in
  `services/interfaces.py`; infra satisfies them structurally.
- Errors: raise `ContextBridgeError(ErrorCode…)`; HTTP/CLI mapping is `errors.ERROR_SPECS`.

## Conventions
- Python 3.12 in `.venv`; ruff (line 100), mypy --strict, pytest. Web: React 19, Vite 8,
  TypeScript **6.0** (not 7: typescript tooling incompatible), Tailwind 4, shadcn/ui, oxlint, vitest.
- Pin exactly: Python via `requirements/dev.txt` + `requirements/constraints.txt`; npm uses
  `save-exact`. shadcn components import the official `cn` package: keep it.
- Never write literal fake secrets in tests: build them with `tests/helpers.fake_secret()`
  (gitleaks and detect-private-key run in pre-commit and `make check`).
- Never log query strings or tokens; logs pass through `domain/redact.py`.
- Stored text is strict (`schema/text.validate_text`); LLM candidate text is lenient (ADR-013).

## Working with the user
3rd-year CSE student. Work phase by phase: explain what and why, list files, give complete code,
copy-paste commands, expected output, and meet every acceptance criterion with tests before moving
on. Explain advanced topics briefly. Use npm (not yarn/pnpm). Commit only when asked.
For browser checks, open the URL of a server the user started (`make serve` / `make dev-web`).
