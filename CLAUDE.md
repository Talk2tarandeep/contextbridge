# ContextBridge: notes for Claude

ContextBridge is a local-first, versioned project-knowledge store for AI-assisted development
("Move your work, not your explanation"). It is a portfolio project built phase by phase.

## Source of truth
- Plan: `docs/PLAN.md` (architecture v2, **locked**; §25 (Phase 1) and §26 (Phase 4) list the
  amendments and win over earlier sections). Phase list and acceptance criteria: §19.
- Decisions: `docs/adr/` (ADR-001…015). Changing §6 DB, §7 schema, §9 merge or §15 MCP needs a new ADR.
- Verified research: `docs/research/landscape.md`, `docs/research/assumptions.md`.

## Status
- Done: Phase 1 (schema as code), Phase 2 (toolchain), Phase 3 (backend foundation + security),
  Phase 4 (database, models, migrations; auth state now lives in the database).
- **Next: Phase 5, context engine and editing API**: `ContextOp`s, pure `apply_ops`, §8 priority
  rules, `ContextService.commit` (§10.2 protocol, optimistic locking), project creation → v1,
  `GET /context`, `POST /context/ops`, sessions CRUD, the I1 property test. Deleting a session must
  follow ADR-015 item 5 (composite keys are NO ACTION).

## Commands (macOS, zsh)
`make setup` · `make check` (everything CI runs) · `make test` (SQLite) · `make test-postgres`
(whole suite on the Docker Postgres) · `make serve` (API on 127.0.0.1:8787, prints a one-time
sign-in link) · `make login-link` (new link while the server runs) · `make migrate` · `make dev-web`
(5173) · `make db-up` (Postgres 16 on 127.0.0.1:5433) · `make lock` (re-pin Python deps) · `make help`.

## Architecture rules (enforced by `make imports`)
- All business logic lives in `packages/core/contextbridge_core` (schema, domain, services, infra).
- Adapters (`apps/api`, `mcp-server`, `cli`) import only `port`, `schema`, `errors`, `settings`,
  `observability`, `local`, and never domain/services/infra/ids directly.
- Core layering: services > infra > domain > schema. Services define interfaces in
  `services/interfaces.py`; infra satisfies them structurally and never imports services.
- Errors: raise `ContextBridgeError(ErrorCode…)`; HTTP/CLI mapping is `errors.ERROR_SPECS`.
- Persistence is `infra/db/`: `models.py` (all §6 tables), `repositories.py` (the only code that
  queries), `stores.py` (auth stores), `engine.py`, and Alembic `migrations/`. Every method of a
  project-scoped repository takes `project_id` first (a test inspects the signatures); history and
  audit repositories are append-only; context items are archived, never deleted.
- Schema change: edit `models.py`, then run
  `CB_DATABASE_URL=sqlite+pysqlite:////<absolute path>/tmp.db .venv/bin/alembic revision --autogenerate -m "<what>"`
  against an empty temporary database, review the file, and replace app column types with plain
  `sa.*` types. `tests/db/test_migrations.py` fails if models and migrations drift apart.

## Conventions
- Python 3.12 in `.venv`; ruff (line 100), mypy --strict, pytest. Web: React 19, Vite 8,
  TypeScript **6.0** (not 7: typescript tooling incompatible), Tailwind 4, shadcn/ui, oxlint, vitest.
- Pin exactly: Python via `requirements/dev.txt` + `requirements/constraints.txt`; npm uses
  `save-exact`. shadcn components import the official `cn` package: keep it.
- Tests use the fixtures in `tests/conftest.py` (`database`, `bridge`, `core_settings`): a fresh
  SQLite file per test, or a fresh Postgres schema when `CB_TEST_DATABASE_URL` is set. Build rows
  with `tests/db/factories.py`.
- Timestamps are timezone-aware UTC everywhere (the `UTCDateTime` column type refuses naive values).
- Never write literal fake secrets in tests: build them with `tests/helpers.fake_secret()`
  (gitleaks and detect-private-key run in pre-commit and `make check`).
- Never log query strings, tokens or database URLs; logs pass through `domain/redact.py`.
- Stored text is strict (`schema/text.validate_text`); LLM candidate text is lenient (ADR-013).

## Working with the user
3rd-year CSE student. Work phase by phase: explain what and why, list files, give complete code,
copy-paste commands, expected output, and meet every acceptance criterion with tests before moving
on. Explain advanced topics briefly. Use npm (not yarn/pnpm). Commit only when asked.
Keep ContextBridge files inside this repository, never in other projects' folders.
For browser checks, open the URL of a server the user started (`make serve` / `make dev-web`).
