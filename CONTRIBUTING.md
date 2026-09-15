# Contributing

ContextBridge is a portfolio project, but it's built to the standard of a real one: typed,
tested, and reviewed by its own CI. This document is how to get a change through that bar.

## Setup

```bash
git clone <this repo>
cd ContextBridge
make setup      # .env, Python venv, web deps, git hooks
make db-up      # local Postgres (optional — SQLite is the default)
make check      # confirm a clean checkout passes everything CI runs
```

See the [README quickstart](README.md#developer-quickstart-macos) for the full command list and
[ARCHITECTURE.md](ARCHITECTURE.md) for how the pieces fit together before making a structural
change.

## Before you write code

- **Read [`docs/PLAN.md`](docs/PLAN.md) §19** for the phase this change belongs to, and its
  acceptance criteria. This project is built phase by phase, each one fully tested before the next
  starts — a change that doesn't map to an existing phase or a clearly-scoped bug fix is worth
  raising as an issue first.
- **Changing §6 (database), §7 (canonical schema), §9 (merge rules), or §15 (MCP)** needs a new ADR
  in `docs/adr/` before the code — these are the sections PLAN.md calls out as requiring one.
- Check `docs/adr/` for whether the decision you're about to make has already been made, and why.

## Architecture rules (enforced by `make imports`)

- All business logic lives in `packages/core/contextbridge_core` (`schema` → `domain` → `infra` →
  `services`, each layer only importing the ones before it in that list).
- Adapters (`apps/api`, `cli`, `mcp-server`) may only import `port`, `schema`, `errors`,
  `settings`, `observability`, `local`, and `credentials` from the core — never `domain`,
  `services`, or `infra` directly, and never each other's code.
- A project-scoped repository method always takes `project_id` first (a test checks the
  signatures). Context items are archived, never deleted; history and audit tables are
  append-only.

`make imports` runs import-linter against `.importlinter` in the root `pyproject.toml`; it's part
of `make check` and CI, so a violation fails the build before it fails review.

## Conventions

- **Python 3.12**, in `.venv`. `ruff` (line length 100) for lint and format, `mypy --strict` for
  types, `pytest` for tests. Pin exact versions in `requirements/dev.txt` +
  `requirements/constraints.txt` (`make lock` re-pins transitives after adding a dependency).
- **Web**: React 19, Vite 8, TypeScript 6.0 (not 7 — current tooling incompatibility), Tailwind 4,
  shadcn/ui, `oxlint`, Vitest. `npm`, not yarn or pnpm; `save-exact` is on, so `package-lock.json`
  always pins exact versions.
- **Timestamps** are timezone-aware UTC everywhere — the `UTCDateTime` column type refuses naive
  values.
- **Never write a literal fake secret in a test.** Build one with `tests/helpers.fake_secret()`;
  `gitleaks` runs in pre-commit and in `make check` and will reject a real-looking one either way.
- **Never log a query string, token, or database URL.** `domain/redact.py` is the one place that
  logging and every renderer route text through before it can leave the process.
- Stored text is validated strictly (`schema/text.py::validate_text`); text an LLM extracted is
  validated leniently (ADR-013) — don't cross the two.

## Tests

- Fixtures live in `tests/conftest.py` (`database`, `bridge`, `core_settings` — a fresh SQLite file
  per test, or a fresh Postgres schema when `CB_TEST_DATABASE_URL` is set) and
  `tests/api/conftest.py` (`client`, `sign_in`). Build test rows with `tests/db/factories.py`
  rather than hand-rolling them.
- A new behavior needs a new test in the layer it belongs to: pure logic in `tests/domain/`, a
  service method in `tests/core/`, an HTTP route in `tests/api/`, a CLI command in `tests/cli/`, an
  MCP tool in `tests/mcp/` (spawns the real stdio server as a subprocess, driven by the official
  `mcp` SDK's own client). `tests/contract/` holds the shared suite that runs against both
  `ContextBridgePort` implementations — extend it, don't duplicate it, when adding a port method.
- `make test` runs the Python suite on SQLite; `make test-postgres` runs it against the Docker
  Postgres (`make db-up` first) — both should pass before a schema or query change is done.
- `cd apps/web && npx vitest run` for the frontend suite.

## Before opening a PR

```bash
make check      # lint, types, architecture contracts, Python tests, web lint/types/tests/build, secrets
```

This is exactly what CI runs. A PR that doesn't pass `make check` locally won't pass it there
either. For a UI change, also verify it by hand in a real browser (`make serve` + `make dev-web`) —
type checking proves the code compiles, not that the feature works.

## Commit and PR style

- Commit messages: what changed and why, not a line-by-line diff summary.
- One logical change per PR where practical; a phase's worth of work (backend + frontend + tests)
  in one PR is normal for this project's own history, since each phase is one coherent, fully-
  tested unit.
- Update `CLAUDE.md`'s status section and `README.md`'s status line when a phase completes — they
  are the project's own running account of what's actually done, not aspirational.

## Reporting a security issue

See [SECURITY.md](SECURITY.md#reporting).
