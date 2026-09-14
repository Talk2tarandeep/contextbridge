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
  Phase 4 (database, models, migrations), Phase 5 (context engine, editing API, sessions),
  Phase 6 (extraction pipeline and proposals, MVP-1 merge), Phase 7 (semantic diff, history,
  restore, "what changed"), Phase 8 (Handoff v1), Phase 9 (Frontend MVP-1), Phase 10 (Git
  verification), Phase 11 (full merge rules and conflict detection) — MVP-1 is fully shipped;
  Phase 10 started MVP-2.
  Creating a project makes v1; `POST /context/ops` and the entity shortcuts (`/tasks`,
  `/decisions`, `/failures`, `/bugs`, `/notes`, `/tech`, `/files`) create v2, v3, ... via
  `ContextService.commit` (optimistic locking on `base_version`). `ContextOp`s live in
  `schema/ops.py`; `domain/ops.py` has the pure `apply_ops`; `domain/priority.py` has the §8 rules.
  `POST /projects/{pid}/imports` runs the §9.1 pipeline (`ImportService`, `domain/chunk.py`,
  `domain/injection.py`, `domain/heuristic_extract.py`, `domain/candidate_scan.py`) through
  `HeuristicProvider` / `AnthropicProvider` / `OpenAICompatibleProvider` (`infra/llm/`) as a
  background job (`jobs` table, `GET /jobs/{id}` polling; a `running` job is marked
  `JOB_INTERRUPTED` on the next start, PLAN §4.7). `domain/merge` (pure: `reduce_within_import` +
  `merge` + `to_context_op`) classifies each candidate MVP-1-style — new → AUTO, touches an
  existing item → REVIEW, exact duplicate → SKIP, injection/secret-flagged → QUARANTINE — into a
  `Proposal`, reviewed and applied (with rebase-on-stale-head) via `POST
  /projects/{pid}/proposals/{prp}/apply`, which converts selected changes to the same `ContextOp`s
  and calls the existing `ContextService.commit`. The full §9.5 rules and the CONFLICT class, plus
  `architecture`/`environment` merging, arrive in Phase 11.
  `domain/diff.py` has the pure `diff` (full field-level diff, `GET /diff?from=&to=`) and
  `ops_from_diff` (the `ContextOp`s that turn one content into another, ignoring the same
  provenance/derived fields `summarize_changes` always has); `restore` (`POST
  /versions/{n}/restore`) is just `ops_from_diff(head, target)` committed through the ordinary
  `ContextService.commit` — an item untouched between the two contents gets no op at all, which is
  what lets restoring to a version with only *removed* items reproduce that version's exact content
  hash. `changes_since` (`GET /changes?since=`) is `diff(v_since, head)` plus the sessions started
  since then; conflicts and Git findings stay stubbed-empty until Phase 11 and Phase 10.
  `domain/handoff.py` has the pure `validate` (§12.3's 8 checks; `GIT_SYNCED`/`GIT_FINDINGS` wait
  for Phase 10) and `render` (one `HandoffPackage`'s facts laid out per target: XML for `claude`,
  Markdown with a different section order for `chatgpt`/`gemini`/`cursor`/`generic` — same
  `_section_lines` data, so all five always cite the same item ids). MVP-1 is unbudgeted (render
  everything active, in priority order); `budget_tokens` only gates the one blocking check,
  `BUDGET_FITS_MANDATORY`. `HandoffService.create_handoff` (`POST /handoffs`) refuses non-blocking
  warnings unless `override_warnings=true`, then stores a `Handoff` row with the rendered text, a
  full `ContextPackage`, and token estimates; `GET /export` builds the same package live
  (`handoff: null`) without storing anything. Every renderer redacts (`domain.redact`) every field
  it prints, so a secret typed directly into a title still never reaches the output.
  The Phase 9 frontend (`apps/web`) is a React 19 + Vite 8 + TypeScript 6 SPA using TanStack Query
  for all data fetching (`api/hooks.ts`) and React Router (component-based `<Routes>`, not the data
  router) for `/app/...`. Routes use `:projectId` rather than PLAN §17's literal `:slug`, since the
  backend addresses everything by `project_id` and slug resolution would add complexity for no
  functional benefit at MVP-1. One unified `pages/ProjectContext.tsx` (shadcn `Tabs`) covers all 11
  sections through the generic `POST /context/ops` (`useCommitOps`), rather than PLAN's per-section
  route table or the entity-shortcut endpoints — inline edit is scoped to add/quick-status/archive;
  re-editing an existing item's other fields is out of scope until a later phase. Requirements,
  Constraints, Current State, Next Actions and Preferences share one parameterized
  `components/context/NotesSection.tsx`, since their schema shape is identical. `api/schema.d.ts` is
  generated by `openapi-typescript` from `apps/web/openapi.json` (checked in, regenerated on demand
  by `make openapi` — never on every build, so the frontend build stays offline-capable).
  `GET /projects` (list) and `GET /projects/{pid}/imports` (list) were added in this phase — the
  dashboard is the first thing that actually needs "list what I have"; Phases 1-8 only ever fetched
  by id. `ProjectRepository.list_for_owner` and `ImportService.list_imports` follow the same
  auth/repository conventions as every other read.
  `infra/git.py`'s `GitRunner` is the only code that shells out to `git` (PLAN §11.1): no shell,
  a fixed allowlist of command templates, every call neutralizes the repo's own config (hooks,
  fsmonitor, external diff/textconv — a repo's `.git/config` can otherwise make git execute
  programs), a SHA regex on the one user-derived argument, `rev-parse --show-toplevel` must equal
  the resolved repo path, and paths inside `~/.contextbridge` are refused. `GitService.sync`
  (`POST /projects/{pid}/git/sync`, `Action.WRITE`, one sync per 10s per project via
  `InMemoryRateLimiter`) runs it outside any DB transaction (up to 10s; SQLite allows one writer,
  so holding a transaction open that long would block every other request) and stores a
  `GitSnapshot` row (retention: newest 50). `domain/git_findings.py` computes the §11.3 findings
  (`DONE_TASK_UNCOMMITTED`, `UNTRACKED_CHANGES_NOT_IN_CONTEXT`, `BRANCH_CHANGED`,
  `COMMITS_SINCE_CONTEXT`, `COMMIT_REFERENCES_TASK` via `rapidfuzz`, `RELATED_FILE_MISSING`) purely
  from (git facts, current content) — recomputed live on every `GET /projects/{pid}/git` and every
  `GET /context`'s `live.git`, not frozen at sync time, so editing a task's status is reflected
  without a new sync. `compute_git_state` in `services/git.py` is a plain function (not a
  `GitService` method) specifically so `ContextService.get_context` can call it directly without
  nesting a second `Database.transaction()` inside its own (the same SQLite deadlock class as the
  `ManualClock` note below). `git_head_at_commit` on new context versions is the latest synced
  `head_sha`, if any. `GIT_SYNCED`/`GIT_FINDINGS` handoff-validation checks still wait for Phase 12
  (they need conflicts too, per that phase's own Build list) even though real Git state exists now.
  `domain/merge/engine.py` implements the full §9.5 exhaustive classification table: the task
  status transition matrix (`_TASK_TRANSITIONS`, with the `reopened=true` + evidence-signal
  exception downgrading a `done`-row CONFLICT to REVIEW `TASK_REOPENED`), decision
  supersede/reintroduce/conflict (`change_type ∈ {change, revert}` with a matching
  `previous_value` → `supersede_decision`; anything else that changes an active decision's value →
  CONFLICT `decision_value`), the staleness rule (SKIP `STALE_IMPORT` when
  `conversation_ended_at` predates the item's last status change — checked *before* comparing
  statuses, so a stale chat re-affirming the current status is still flagged, not treated as a
  silent duplicate), §9.6.1 failure-repeat detection (lexical `token_set_ratio ≥ 80`, plus the
  decision-only structural check — stem-aware, since PLAN's own worked example pairs "Poll ...
  every 5 seconds" against the value "polling"), and `TECH_CONTRADICTS_DECISION`. Sections whose
  rule is just "new → AUTO, exact duplicate → SKIP (+ AUTO enrichment), POSSIBLE match → REVIEW"
  share one `_classify_generic`; `architecture`/`environment` stay out of merge entirely (same
  reasoning as Phase 6: no acceptance criterion needs them). `ProposedChange.op` gained
  `supersede_decision`; `existing_item_fields`/`op_from_entity` are now exported from
  `domain.merge` so `services/conflicts.py`'s obsolete-check and resolution reuse the same field
  shapes `apply_proposal` stored.
  `ImportService.apply_proposal` now takes `conflict_choices` (PLAN §9.8): `defer` (default) writes
  an unresolved `conflicts` row (deduped by checking the unresolved-fingerprint unique index
  *before* inserting, not by catching its violation — a transaction with several new conflicts
  never has to recover from one mid-transaction constraint error); `accept_incoming`/`custom`
  commit alongside the AUTO/REVIEW changes in the *same* version; a selection that only creates
  deferred/kept-existing conflicts writes no version at all (I7). The rebase stability check now
  covers `conflict_choices` ids too, not just `selected_change_ids`. `services/conflicts.py`
  (`GET/POST /projects/{pid}/conflicts...`) resolves a previously-deferred conflict: if the head no
  longer holds `existing_value`, it's auto-dismissed (`OBSOLETE`) rather than applying a decision
  made against a state that no longer exists (PLAN §9.9).
- **Next: Phase 12, compression, quality score, full handoff validation** (budget packing §12.4,
  the quality scorer §13, `GIT_SYNCED`/`GIT_FINDINGS`/conflict handoff-validation checks, the
  optional tiktoken estimator). Deleting a session must follow ADR-015 item 5 (composite keys are
  NO ACTION).
- `tests/helpers.ManualClock` now defaults to the real current time, not a hardcoded calendar date
  — a frozen past date breaks every cookie-based sign-in test once real time passes it (httpx's
  cookie jar drops a `Set-Cookie` whose `Expires` is already in the past). If a whole batch of API
  tests suddenly fails with `UNAUTHENTICATED` right after sign-in, check this first before assuming
  new code broke auth.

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
  with `tests/db/factories.py`. API tests additionally use `tests/api/conftest.py`'s `client` and
  `sign_in`.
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
