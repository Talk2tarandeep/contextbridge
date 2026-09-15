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
  verification), Phase 11 (full merge rules and conflict detection), Phase 12 (compression,
  quality score, full handoff validation), Phase 13 (MCP server), Phase 14 (the `cb` CLI),
  Phase 15 (Frontend MVP-2) — MVP-1 is fully shipped; **the MVP-2 gate (success criteria 11: Git
  verifies the real state, and 12: MCP lets a compatible agent query context) is demonstrated —
  MVP-2 is complete.** Phase 16 (auth and security hardening) is also done — see its own paragraph
  below and [SECURITY.md](SECURITY.md) for the full threat-model review. Phase 17 (real-time,
  WebSockets), Phase 18 (demo seed and UI polish), and Phase 19 (deployment and cloud mode) are
  done too — see their own paragraphs below. Phase 20 (documentation and portfolio) is also done —
  see its own paragraph at the end of this section. **All 20 phases of PLAN §19 are complete.**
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
  `domain/handoff.py` has the pure `validate` (all 10 §12.3 checks, including `GIT_SYNCED` and
  `GIT_FINDINGS` since Phase 12) and `render` (one `HandoffPackage`'s facts laid out per target:
  XML for `claude`, Markdown with a different section order for `chatgpt`/`gemini`/`cursor`/
  `generic` — same `_section_lines` data, so all five always cite the same item ids). Without a
  budget, a handoff still renders everything active, in priority order; `budget_tokens` triggers
  real §12.4 selection (below). `HandoffService.create_handoff` (`POST /handoffs`) refuses
  non-blocking warnings unless `override_warnings=true`, then stores a `Handoff` row with the
  rendered text, a full `ContextPackage`, and token estimates; `GET /export` builds the same
  package live (`handoff: null`) without storing anything. Every renderer redacts (`domain.redact`)
  every field it prints, so a secret typed directly into a title still never reaches the output.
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
  `head_sha`, if any.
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
  `domain/quality.py` (§13) computes the quality score: `compute_content_dimensions` (six
  dimensions — goal clarity, current state, tasks, next action, decisions, failure memory) is a
  pure function of `ContextContent` alone; `compute_content_score` (the same six, weighted-
  averaged) is what `ContextService._write_version` freezes into `ContextVersion.context_quality`.
  `compute_quality` is the live report `GET /context`'s `live.quality` and the new `GET
  /projects/{pid}/quality` both return: it adds a seventh `git_consistency` dimension when a repo
  is linked, then subtracts the two live penalties (unresolved conflicts, capped at −20; a
  proposal pending more than 7 days, −5). Every dimension carries `reasons` (e.g. "1 of 2 active
  decision(s) have no reason") so the score is never a black box. `content_score` deliberately
  never includes Git or the penalties — both are live facts that can change after a version is
  written, so freezing them into an immutable version row would go stale; only the live
  `QualityReport` combines everything.
  `domain/handoff.py`'s `select_for_budget` (§12.4) is the real budget packer: the fixed header,
  every `critical`/`do_not_repeat` item, every unresolved conflict, and every Git warning/error
  finding are always kept (conflicts and Git findings are rendered as their own always-included
  sections — `render` gained `open_conflicts`/`git` params — since they aren't `ContextContent`
  items with an id `mandatory_item_ids` can track). The rest of the budget is filled greedily by
  `score = priority_weight × recency ÷ token_cost` (weights 8/4/1 for high/medium/low; recency 1.0
  / 0.7 / 0.4 for items touched in the last 3 / 10 / more versions), costed against the *exact*
  wrapped line each renderer will emit (its XML `<item>` tag or Markdown comment marker), not just
  the bare text — otherwise hundreds of small per-item underestimates compound into a real overrun.
  Left-out items are counted, never silently dropped: `HandoffInfo.omitted` and a "+N more ... items
  omitted" line per section. `HandoffService.create_handoff` now computes `full_context_tokens` from
  an unbudgeted render (previously always equal to `output_tokens`, which was only true because
  nothing could shrink the output yet) separately from the actual, possibly-compressed
  `output_tokens`. `validate`'s `NO_UNRESOLVED_CONFLICTS` is real now (was hardcoded `passed=True`);
  `GIT_SYNCED` (skipped unless a repo is linked) and `GIT_FINDINGS` (skipped until a sync exists)
  read the same `GitStateSummary` `live.git` already carried.
  Scope note: PLAN §19 Phase 12 lists the tiktoken estimator as optional, and no acceptance
  criterion needs it (every number is already an honestly-labelled `heuristic_v1` estimate) — it's
  deferred rather than added speculatively; `TokenMethod` already reserves the literal for later.
  Phase 13 (`mcp-server/contextbridge_mcp/`, MCP.md) needed a real prerequisite that didn't exist
  yet: project-scoped API tokens. `domain/auth.ApiTokenRecord` + `ApiTokenRepository` +
  `AuthService.create_token`/`list_tokens`/`revoke_token`/`authenticate_token` (`POST/GET
  /auth/tokens`, `DELETE /auth/tokens/{id}`) mint a `cbt_`-prefixed token (only its SHA-256 hash is
  stored, matching session/login-code handling); `authorize()` already handled a `kind="token"`
  Actor correctly (scope + permission both intersected with the owning user's real role) from
  Phase 3's original design, so no authorization-layer changes were needed there. New top-level
  `contextbridge_core.credentials` (`read_token`/`write_token`, `~/.contextbridge/credentials.toml`
  mode 0600, keyed by project id) is shared by the MCP and CLI adapters — the only core module
  besides `port`/`schema`/`errors`/`settings`/`observability`/`local` adapters may import, because
  the two adapters may never import each other's code (import-linter's independence contract) and
  duplicating security-sensitive file-permission handling would risk the two copies drifting apart.
  `mcp-server/contextbridge_mcp/binding.py` resolves `--project <slug>` → `CONTEXTBRIDGE_PROJECT` →
  `.contextbridge/project.toml` walk-up (PLAN §15.3), then does the full §15.4 Actor-resolution
  chain (slug → project id via the new `resolve_project_by_slug` port method, credentials-file
  lookup, `authenticate_token`, and — since the credentials file is keyed by the project id the
  slug already resolved to — a real integrity check that the token's *stored* `scope_project_id`
  still matches, catching a stale or hand-edited credentials entry) and raises `BindingError`
  (printed to stderr, exit 1) on any failure. `server.py` builds the `MCPServer` (SDK v2, ADR-009):
  every tool returns a Pydantic model (`outputSchema` + `structuredContent`) or, for the four read
  tools whose text a secret could hide in, is built from `HandoffService.render_context`'s already-
  redacted, already-data-framed Markdown (a new, unstored preview variant of `create_handoff`'s
  render+select pipeline) rather than raw `ProjectContext` fields — `domain.redact` isn't reachable
  from an adapter, so reusing the one already-redacted text this way was the only provably-safe
  option short of adding a second redaction path. `get_recent_changes`/`get_context_diff` return a
  `formatting.DiffSummary` (item ids and which fields changed) rather than the raw `ContextDiff`,
  for the same reason — `FieldChange`/`DocumentDiff.before/after` are intentionally unredacted
  today (the web diff viewer's own tool), which is fine for a signed-in human but not for MCP
  output. `domain/agent_changes.py` (`agent_changes_to_extraction`) turns `update_context`'s typed
  `AgentChange` union (`schema/mcp.py`) into an `ExtractionResult`, so the *same* §9 `merge` an
  import uses classifies it — `SetTaskStatus.reopened` only downgrades a done-task CONFLICT to
  REVIEW when the synthetic evidence quote also carries a reopen-signal word (`merge`'s own rule,
  not import-specific), so the converter writes "Reopening: {title}" as that evidence when
  `reopened=true`; `SetBugStatus` reuses the *existing* bug's real severity (found by normalized-
  title lookup against `head`) rather than guessing one, since a wrong guess would misfire
  `_classify_bug`'s severity-changed comparison. `ImportService.update_context_from_agent` (proposal
  creation) and the shared `apply_auto_changes` (only ever selects change ids it has itself
  filtered to `cls == "AUTO"`) are the two MCP write tools' real bodies; `save_context` reuses the
  *existing* `start_import`/`run_import_job` pipeline synchronously (no background job needed —
  stdio is already one blocking call per tool) then calls the same `apply_auto_changes`.
  A real authorization gap surfaced here and was fixed, not routed around: `apply_proposal`
  (and `ContextService.commit` underneath it) require `Action.WRITE`, but an MCP token's *highest*
  permission is `propose` (`{READ, PROPOSE}` — the `mcp_permission` CHECK constraint forbids
  `write`/`admin` on an `mcp` token by design) — under the original code, `mcp_auto_apply` could
  never actually auto-apply anything for a real MCP token. Both methods gained an explicit
  `required_action: Action = Action.WRITE` parameter (default preserves every existing caller's
  behavior unchanged); only `apply_auto_changes` passes `Action.PROPOSE`, justified because
  `mcp_auto_apply` is itself `Action.ADMIN`-gated (`PATCH /projects/{id}/mcp-auto-apply`) — a
  project owner has already pre-authorized *exactly* "let system-classified AUTO changes land
  without per-instance review" before this path can ever run, and the caller never chooses which
  ops execute (only ids it has already filtered to `AUTO`). Rate limits (§15.4): `save_context`
  (`start_import` with `source_kind="mcp"`) 20/hour and `update_context` 60/hour are core-side, per
  token, via a new `ImportService._rate_limit_mcp` (never applied to the REST `/imports` path,
  which always has a non-`mcp` `source_kind`); reads (600/hour) are adapter-side, since the core
  has no single chokepoint spanning seven different read methods, and one MCP process already
  serves exactly one project for exactly one token — a process-wide in-memory bucket *is* the
  per-token limit in practice. `cli/contextbridge_cli/mcp_install.py` (`cb mcp install`'s real
  body — the Typer shell arrives in Phase 14 per that phase's own Build list) writes `.mcp.json`
  and `.contextbridge/project.toml`, and stores the token via `credentials.write_token` — never
  into `.mcp.json`, matching PLAN §15.4's explicit "never in the host's MCP config file" rule
  (that file is routinely committed to Git). Integration tests (`tests/mcp/`) spawn the real
  `contextbridge-mcp` entry point as a subprocess and drive it with the official `mcp` SDK's own
  stdio client — not an in-process shortcut — covering every tool/resource/prompt, the auto-apply
  policy end-to-end, all three startup-refusal cases, quarantine, and stdout discipline.
  **Not yet run: the PLAN §19 Phase 13 acceptance (4) manual trial in the real Claude Code app**
  (only the SDK-client integration tests have exercised the protocol layer) — see MCP.md's host
  compatibility table, which is honest about this gap rather than claiming it.
  Phase 14 (`cli/contextbridge_cli/`) built the real `cb` Typer app on top of the `mcp install` body
  Phase 13 already had. Every command follows §16.1 exactly: parse, build a `LocalContextBridge`
  (`binding.open_bridge`), call one port method as the local owner (`binding.owner_actor` —
  `cb` never needs its own API token; it *is* the trusted local process, like `mcp_install.main()`
  already was), render with Rich. `binding.py` resolves `--project <slug>` →
  `CONTEXTBRIDGE_PROJECT` → `.contextbridge/project.toml` walk-up, the same order and file format
  the MCP server binds with (PLAN §15.3) — re-implemented here rather than imported, since adapters
  may not import each other's code; `write_project_toml` is the one place both `cb init` and
  `cb mcp install` write that file, so the format can't drift between them. `errors.handle_errors`
  is the single `@handle_errors` decorator every command wraps itself in: it catches
  `ContextBridgeError` and exits with `exc.spec.cli_exit` (PLAN §14.2) printing one sanitized line,
  falling back to exit 10 for anything unexpected (`CB_DEBUG=1` shows the traceback). `cli_state.py`
  (CLI-only, unlike `credentials.toml`: neither the MCP server nor the API ever reads these) holds
  `~/.contextbridge/config.toml` (default target/budget, unused by any command yet — no acceptance
  criterion needs a default-reading command, so nothing reads it back) and `state.toml` ("last seen
  version" per project, read and updated by `cb changes`).
  `cb tasks|decisions|failures|bugs add|list|...` (`commands/entities.py`) share one
  `_add`/`_set_status`/`_list` implementation over the generic `AddItem`/`SetItemStatus` ops — the
  same path `cb edit` and the web UI's inline edit use — but each entity only exposes the
  status-transition subcommands its own schema actually supports: PLAN §16.3's bracket notation
  ("add|done|start|list") is illustrative, not identical across entities, since failed attempts
  have no status field at all (only `outcome`, set once) and bugs have their own open/resolved/
  wontfix vocabulary rather than tasks' five-value one.
  `cb edit` (`yaml_edit.py`) dumps the whole `ContextContent` to YAML, opens `$EDITOR` (`click.edit`,
  already a transitive dependency via Typer), and diffs the edited YAML against the original to
  build `ContextOp`s itself — `AddItem` for an entry with no `id`, `ArchiveItem` for an id that
  disappeared, `UpdateItemFields` with *only* the fields that actually changed. This is CLI-side,
  independent-looking logic rather than a reuse of `domain.diff.ops_from_diff` (which computes the
  same *kind* of thing for `restore`) because adapters cannot import `contextbridge_core.domain` —
  duplicating the "diff two contents into ops" idea at this small scale was the only option, not an
  oversight. One real, checked gap: a *new* architecture component needs a system-assigned `cmp_`
  id, and only `domain.ids.new_id` (equally off-limits to an adapter) can mint one safely, so adding
  one through `cb edit` is refused with a clear message (existing components stay fully editable) —
  use the web UI for that, same as decision-supersede below.
  `cb save` (`commands/save_cmds.py`) runs `start_import` → `run_import_job` synchronously (a CLI
  call is already one blocking round trip; there is no polling client to report progress to) →
  `get_proposal`, then either auto-applies every `AUTO`-class change (`--yes`, matching PLAN's own
  `cb save fixture.md --yes` acceptance example) or walks the reviewer through AUTO/REVIEW/CONFLICT/
  QUARANTINE interactively — CONFLICT only offers `defer`/`keep_existing`/`accept_incoming` from the
  CLI (a `custom` resolution needs a structured replacement value; use `cb conflicts resolve
  --custom` afterwards, or the web UI), and QUARANTINE is never applied without an explicit
  `--release-quarantine <id>`, which is added to `selected_change_ids` automatically since
  `apply_proposal` only honors a released quarantine id that is *also* selected.
  `cb handoff`'s exit code deliberately does not come from `create_handoff`'s own error path: PLAN's
  own exit-code table promises `2` specifically for "handoff warnings not overridden", but
  `create_handoff` raises plain `VALIDATION_ERROR` (exit 1) for that case internally (only a
  *blocking* check failure raises `HANDOFF_BUDGET_TOO_SMALL`, which does map to exit 2). So `cb
  handoff` calls `validate_handoff` itself first, prints the full checklist either way, and exits 2
  directly when there are unoverridden warnings — matching PLAN's table exactly, at the cost of one
  extra port call. `cb resume` renders through `render_context` (the same unstored preview MCP's
  `get_project_context` uses) rather than `create_handoff` as PLAN's table literally says, since
  "prompt only" in that table means exactly what `render_context` already is: a read, not a stored
  `Handoff` row. `cb git` is two explicit subcommands (`status`, `sync`) rather than PLAN's `cb git
  [sync]` bare-form shorthand, because Typer's group-level vs subcommand-level option parsing makes
  a shared `--project` ambiguous about which side of the optional subcommand name it belongs on.
  `cb import FILE` validates a `.contextbridge.json` package (parses it, reports its integrity
  check's own result), then — since Phase 20 closed this gap — restores/migrates it: the same
  package-content-to-`ExtractionResult` conversion pattern `domain/agent_changes.py` already uses
  for MCP (`domain/package_import.py`), through the ordinary §9 merge classifier and proposal
  review, never a direct write (`--validate-only` keeps the old parse-only behavior; `--yes`
  auto-applies the AUTO-class result, matching `cb save`). `cb server` shells
  out to `python -m contextbridge_api.manage serve` (a process boundary, not an import, so it stays
  outside the adapter-independence contract) and forwards only `--port`, matching that command's
  actual signature — there is no `--host` override, on purpose: PLAN §18.8 fixes local mode to
  127.0.0.1 only. `cb doctor` runs Python/git/provider-key/credentials-permission checks plus one
  real integrity check — constructing `ProjectContext` re-validates `meta.content_hash` against the
  content (`schema/snapshot.check_hash`) on every `get_context` call, so a deliberately corrupted
  `context_versions.content_hash` surfaces as a caught `ValidationError`, reported as a failed check
  (exit 10) rather than an unhandled crash. `cb demo` (PLAN's own table marks it stage **P**, not
  **M2**) is deferred along with every other post-MVP-2 item, not built speculatively.
  Every command was exercised for real end to end (`cb init` → `cb tasks add` → `cb save --yes` →
  `cb status`/`cb log`/`cb diff` → `cb handoff --force` → `cb resume` → `cb export`/`cb import` →
  `cb doctor` → `cb mcp install`), not just unit-tested — `tests/cli/test_e2e.py` covers the PLAN
  §19 Phase 14 acceptance (1) scripted run, `tests/cli/test_doctor.py` covers acceptance (4) against
  a real corrupted row, and `tests/cli/test_yaml_edit.py` covers `ops_from_edit` as pure functions
  against the SentinelPay fixture. `typer`/`rich`/`pyyaml`/`tomli-w` are now pinned in
  `cli/pyproject.toml`; `flake8-bugbear`'s `extend-immutable-calls` was extended with
  `typer.Argument`/`typer.Option` in the root `pyproject.toml`, since Typer's own pattern of calling
  them as parameter defaults is not the mutable-default bug B008 otherwise catches.
  Phase 15 (Frontend MVP-2) needed one small backend addition first: "Publish for MCP" (PLAN
  §12.1) was schema-ready since Phase 4 (`projects.published_handoff_id`, `settings.mcp_auto_apply`
  both already existed) but had no service method and no read path exposing either — the MCP
  resource `contextbridge://project/handoff/latest` was a hardcoded placeholder, and `ProjectSummary`
  didn't return `mcp_auto_apply` at all, so the Phase 13 toggle had nothing to reflect its own state
  back. `HandoffService.publish_handoff`/`unpublish_handoff` (`Action.ADMIN`, same class of decision
  as `set_mcp_auto_apply` — an owner deciding what an MCP client can read) set/clear
  `projects.published_handoff_id`; `ProjectSummary` gained both fields; `resource_latest_handoff`
  now actually reads `published_handoff_id` and serves that handoff's `content_markdown`, or the
  same honest placeholder if nothing is published yet — verified against the real MCP resource
  read in `tests/mcp/test_server.py`, not just the REST endpoint. New routes:
  `POST/DELETE /projects/{pid}/handoffs/{hid}/publish` and `.../handoffs/publish`.
  Two real bugs surfaced in the Phase 9 frontend while building the conflicts UI, and were fixed
  as part of this phase rather than worked around: `ProposalReview.tsx` grouped `CONFLICT`-class
  changes into "Needs review" with a checkbox, but `apply_proposal` explicitly rejects a `CONFLICT`
  id in `selected_change_ids` (it belongs only in `conflict_choices`) — checking one and clicking
  Apply was a guaranteed API error, never exercised by a test because no fixture had a CONFLICT
  change. Fixed by giving CONFLICT its own, checkbox-less section ("recorded as a conflict when
  applied"); confirmed live end-to-end in the browser: importing the PLAN's own PostgreSQL-vs-
  MongoDB worked example now shows the conflict correctly excluded from the Apply selection, and
  resolving it afterward on the new Conflicts page produces the real new version. Separately,
  `HandoffWizard.tsx` gated the "Create anyway" override checkbox on `!validation.ok`, but `ok` is
  `false` **only** when a *blocking* check fails (`schema/handoff.ValidationResult`) — a real
  warning-only response (`ok: true, has_warnings: true`) never showed the override checkbox at all,
  and the Create button's own disabled condition let a warnings-only handoff attempt creation
  without `override_warnings`, which the API then rejects. The existing test's own fixture had this
  backwards too (`ok: false` for a "warning-only" case) and was masking it. Fixed by gating on
  `has_warnings` for the checkbox and `!ok || (has_warnings && !overrideWarnings)` for the button;
  a new test locks in the blocking-and-warnings-together case (no override, no matter what).
  `components/conflicts/ConflictCard.tsx` (side-by-side existing/incoming JSON, provenance, and
  keep/accept/custom actions — "custom" opens a JSON textarea seeded with the existing value, since
  `ResolveConflictRequest.custom_value` is a free-form object with no per-kind schema to build a
  narrower form from) and `components/git/GitPanel.tsx` (branch/head/counts/findings/changed-files/
  recent-commits, plus Sync) are both dumb, prop-driven components reused verbatim on their own
  pages (`ProjectConflicts.tsx`, `ProjectGit.tsx`) and embedded live on `ProjectOverview.tsx` —
  Overview's own Sync button is wired to a real `useGitSync`, not a no-op, so "sync from the
  summary card" actually works. `components/quality/QualityRing.tsx` is a plain inline SVG (no
  charting library) whose text scales with its `size` prop (`fontSize: size * 0.24`, sub-label
  hidden below 64px) specifically so the same component reads correctly both as Overview's large
  ring-with-reasons and as the dashboard's small per-project health badge
  (`Projects.tsx`'s `ProjectHealthBadges`, which also shows the most-recent handoff's compression
  percentage — `list_handoffs` orders oldest-first by ULID, so "most recent" is `.at(-1)`, not
  `[0]`). `ProjectActivity.tsx` (the "Activity" timeline) is built entirely from data every project
  already has — versions plus sessions, interleaved by timestamp — since the durable, per-action
  audit log is Phase 16 (Final Polish) work; PLAN's own route table marks Activity "M2 / P", and
  this is what "what happened and who did it" looks like before that log exists, not a placeholder
  for it. `pages/Mcp.tsx` (global `/app/mcp`, project-selector-driven) and the shared
  `components/tokens/TokenTable.tsx` (also used by `Settings.tsx`'s now-real token management card)
  cover per-client setup, the `mcp_auto_apply` toggle, and MCP-scoped token creation/revocation —
  all exercised for real end to end in the browser (create, list, revoke; toggle auto-apply on and
  off; publish and unpublish a handoff and confirm the MCP resource actually changes), not just
  unit-tested. New Vitest coverage for the phase's own acceptance (3):
  `ConflictCard.test.tsx`, `GitPanel.test.tsx`, `QualityRing.test.tsx`, plus the CONFLICT-grouping
  fix in `ProposalReview.test.tsx` and the warnings/override fix in `HandoffWizard.test.tsx`.
  Phase 16 (auth and security hardening) closed the loop on §18: most of the §18.9 test suite
  already existed, built up phase by phase and re-verified here (injection/secret corpora, the Git
  canary, host/origin/CSRF, oversize/deep-JSON/bidi/ReDoS, lockout, MCP permission and rate-limit
  tests, package-tamper detection via `ContextPackage`'s own hash check, `pip-audit`/`npm audit`
  already wired into a dedicated CI job) — the real gaps were refresh-token rotation, the audit
  log, project delete, and cloud registration, all genuinely new work. `RefreshTokenRecord`
  (`domain/auth.py`) chains every token minted from one login by a shared `family_id`;
  `AuthService.login_with_password` issues one only in cloud mode (`CoreSettings.access_ttl_minutes`
  = 15, `refresh_ttl_days` = 7 — local mode keeps its single 8-hour link-based session, unchanged);
  `refresh_session` rotates (revokes the presented token, mints a new one in the same family) and
  `logout` revokes a family outright. Presenting an already-revoked token — indistinguishable, from
  the server's side, between "the legitimate client already rotated past it" and "this is a replay
  of a stolen token" — revokes the **whole family** (PLAN's own accepted trade-off), satisfying
  acceptance (2); `REFRESH_TOKEN_PREFIX = "cbr_"` is registered with `domain/redact.py` like every
  other ContextBridge-issued secret. `POST /auth/register` (`create_user` then the same
  `login_with_password` path a returning user takes, so a new account gets the identical
  access-plus-refresh pair) and `POST /auth/refresh` read the new `cb_refresh` cookie — httpOnly,
  `SameSite=Strict`, and scoped to `/api/v1/auth` specifically so it is never sent to (or readable
  via a bug in) any other route. The `audit_logs` table and its `AuditLogRepository` existed since
  Phase 4 but were barely used (`project.create`, `context.commit` only); a shared
  `repositories.new_audit_log` builder (used directly by services holding a `Database`, and behind
  a new `AuditWriter` Protocol + `SqlAuditLogStore` for `AuthService`, which — like every store it
  already depended on — has no `Database` of its own) now records the seven categories acceptance
  (3) names: login (both the link and password paths), failed login, token create/revoke, handoff
  created, export, project deleted, and `authz.denied` — the last one fires inside
  `AuthService.authorize()` itself, so every service that calls it is covered automatically, with
  no per-call-site opt-in to forget. One real bug surfaced and was fixed while wiring this in:
  `authz.denied` fires precisely when a project may not exist at all (PLAN §18.4's "not visible"
  branch covers both cases on purpose, so a caller can't tell them apart) — writing that id into
  `audit_logs.project_id`, a real foreign key, would throw on a truly nonexistent project and turn
  a clean 404 into a 500; the fix records it in the plain `entity_id` column instead and leaves
  `project_id` NULL for that one action. `GET /projects/{pid}/audit` is owner-only
  (`Action.ADMIN`, `ContextService.list_audit_log`) and renders as an `AuditLogCard` on the
  Activity page (`apps/web/src/pages/ProjectActivity.tsx`) — PLAN's own route table had always
  marked Activity "M2 / P" for exactly this: a real audit trail belongs there once one exists.
  `DELETE /projects/{pid}` (`ContextService.delete_project`) was, like Phase 15's Publish-for-MCP,
  schema-ready but never wired — `ProjectRepository.delete` and its ON DELETE CASCADEs existed
  since Phase 4; the frontend's `DeleteProjectCard` (bottom of `ProjectOverview.tsx`) requires
  typing the project's slug to confirm, the same friction a real `rm -rf` deserves. The full CSP
  (`CONTENT_SECURITY_POLICY` in `apps/api/contextbridge_api/headers.py`,
  `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`) applies to
  every response except `/api/v1/docs`, which needs a relaxed policy to load Swagger UI's CDN
  script — a deliberate, narrow exemption, not an oversight. The one genuinely new §18.9 test:
  `tests/security/test_idor_matrix.py` walks the live FastAPI route table for every
  `GET /projects/{pid}/...` route and asserts each one 404s for a project the actor does not own
  — PLAN's own "automated cross-project matrix across every route" — rather than a hand-maintained
  list that silently stops covering a route the day someone adds one. [SECURITY.md](SECURITY.md)
  is the Phase 16 threat-model review itself: every §18.2 row (T1–T12) mapped to its control, its
  test, and — where one exists — its residual risk stated plainly rather than hidden, satisfying
  acceptance (1) and (4).
  Phase 17 (real-time, WebSockets) added `WS /api/v1/ws`: one connection per browser tab,
  authenticated with the same `cb_session` cookie every REST route uses, and origin- and
  host-checked by hand inside the handler itself — `HostCheckMiddleware`/`OriginCheckMiddleware`/
  `RequestContextMiddleware`/Starlette's own `CORSMiddleware` all gate on `scope["type"] == "http"`
  and pass a WebSocket handshake straight through untouched, so none of the usual protection
  applies to `/ws` unless this route repeats it (`apps/api/contextbridge_api/routers/ws.py`).
  A client subscribes to a project by sending `{"action": "subscribe", "project_id": ...}` after
  connecting (PLAN's own "per-project channels, with a membership check on subscribe" — a
  post-connect message, not a URL parameter, is what makes that check re-run on every subscribe,
  not just once at handshake time); the check is exactly `port.get_project(actor, project_id)`,
  the same `Action.READ` floor every other read route already enforces, so a socket that isn't a
  member gets `{"type": "error", ...}` for that one project, not a fabricated new authorization
  path. Five events: `job.progress`, `job.done`, `context.version_created`, `git.synced`,
  `conflict.created`. The core stays transport-agnostic (MCP and the CLI have no WebSocket
  concept): a new `EventPublisher` Protocol (`services/interfaces.py`) — structurally identical in
  spirit to Phase 16's `AuditWriter` — is injected into `ContextService`, `GitService` and
  `ImportService`; `infra/events.NullEventPublisher` is the default every adapter except `apps/api`
  gets. `ContextService.commit` (the one write path behind manual edits, restore, proposal apply,
  *and* conflict resolution) publishes `context.version_created` once, after its transaction
  commits — covering all four of those call sites for free. `ImportService` publishes
  `job.progress` when a job moves to `running` and `job.done` at either terminal state (`_fail`, or
  the success path in `_run_pipeline` — the pipeline's own granularity was already just those two
  points; Phase 17 didn't invent new checkpoints), and `conflict.created` from `apply_proposal`,
  but only for a conflict genuinely recorded as `unresolved` — one that arrived pre-resolved
  (`accept_incoming`/`custom`/`keep_existing`) isn't "look at this," so `_record_conflict` now
  returns the new row's id only when it actually needs a human. `GitService.sync` publishes
  `git.synced` with the same `GitStateSummary` the REST route returns.
  `apps/api/contextbridge_api/ws.py`'s `ConnectionHub` is the one piece that has to cross threads:
  every service method here runs on FastAPI's threadpool (every route in this codebase is a sync
  `def`, and import jobs run via `BackgroundTasks`) — never on the event loop that owns the
  sockets — so `ConnectionHub.publish` (the method that satisfies `EventPublisher`) reaches the
  loop with `asyncio.run_coroutine_threadsafe`, using a loop reference `create_app`'s `lifespan`
  captures at startup. **The one real bug this phase produced, and the reason it has its own
  regression test:** `create_app` originally built a *fresh* `ConnectionHub` whenever a caller
  passed a pre-built `port`, instead of using the hub that caller had already wired into that
  bridge's services — which is exactly what every real caller does (`manage.py`'s `serve()` needs
  the bridge before it can print the sign-in link). Every WS test passed anyway, because they all
  used the *other* shape (`create_app` building its own bridge+hub together) — the bug was only
  caught by hand, running the real dev server in two browser tabs and watching the second one not
  update. `create_app` now takes an explicit `ws_hub` parameter instead of guessing, `manage.py`
  passes the same hub it gave the bridge, and
  `tests/api/test_websockets.py::test_a_pre_built_bridge_and_hub_still_receive_events` pins the
  externally-built-bridge shape down so this exact class of bug can't silently reappear. A second,
  much smaller real gap: uvicorn has no WebSocket support at all without the `websockets` package
  installed (`apps/api/pyproject.toml` now pins `websockets>=17,<18`) — it silently 404s every
  upgrade request instead of erroring at startup, which is also why this only surfaced in the
  browser, never in `TestClient`-based tests (their ASGI transport talks to the app directly,
  bypassing uvicorn's protocol layer entirely).
  The frontend (`apps/web/src/api/ws.ts`'s `RealtimeConnection`, a singleton) reconnects with
  exponential backoff (1s, 2s, 4s, ... capped at 30s, reset to 1s after a successful reconnect) —
  acceptance (4), covered by `ws.test.ts` against a fake `WebSocket` (jsdom's own would attempt a
  real connection) driven with vitest's fake timers, not real ones. `useRealtime` (`api/hooks.ts`)
  is mounted once per project, in `ProjectShell`, not per page: `context.version_created`/
  `git.synced`/`conflict.created` all just invalidate `['context', projectId]`, since that one
  query's `live` already carries Git state and open conflicts; `job.progress`/`job.done` instead
  patch `['job', jobId]` directly, leaving `useJob`'s own 800ms polling as its fallback. The
  Build list's "falls back to polling" is a slow (15s) poll of `['context', projectId]` that
  `useRealtime` itself runs only while the socket is disconnected — nothing needed a second
  polling path bolted onto a query that never had one.
  Phase 18 (demo seed and UI polish) added `cb demo` (`demo/session*.md` + `Makefile`'s `make
  seed`, both new; `cli/contextbridge_cli/commands/demo_cmds.py`): the SentinelPay story as four
  *real* imports through the real heuristic pipeline — the same `start_import` ->
  `run_import_job` -> `get_proposal` -> `apply_proposal` sequence `cb save` uses, not a hand-built
  fixture — plus a throwaway Git repository (built fresh under the system temp dir on every run,
  since `GitRunner` refuses any path under `~/.contextbridge`, PLAN §11.1) with one uncommitted
  file so the dashboard has a real `DONE_TASK_UNCOMMITTED` warning to show, and a *budgeted*
  stored handoff so "a real token reduction" (acceptance 1) is a measured number, not an unbudgeted
  1:1 render. **A real bug surfaced and was fixed here, not routed around:** the four transcripts
  originally carried fabricated `conversation_ended_at` timestamps spread across several fictional
  past days, for a realistic-looking timeline — but every session is actually *applied* in real
  time, one right after another, so a later session's fictional past date predated the
  `status_changed_at` the previous session had just stamped with the real clock. That silently
  tripped the §9.5 staleness rule (`STALE_IMPORT`) on every task-status candidate, SKIPping every
  transition while unrelated field updates on the same change (e.g. `related_files`) still applied
  — invisible in the CLI's own summary output (it only prints the resulting version number, which
  still advanced normally) and only caught by exporting the seeded context and finding every task
  stuck at its original status. Fixed by dropping `conversation_ended_at` from the import request
  entirely (an import with no known date is "treated as current" per the staleness rule itself,
  PLAN §9.5) while keeping the fabricated dates on the *session's* own `started_at`/`ended_at` —
  cosmetic only, so the Activity timeline still shows four sessions spread realistically across
  days. `tests/cli/test_demo_cmds.py` locks in both the status transitions and the budgeted
  handoff's token reduction so this class of bug can't silently reappear. The frontend got a ⌘K
  command palette (`apps/web/src/components/CommandPalette.tsx`, `cmdk` via shadcn's `command`
  component — note `CommandDialog` in this shadcn version does *not* wrap its children in
  `<Command>` itself, unlike older shadcn releases; forgetting that wrapper crashes cmdk's internal
  store with `Cannot read properties of undefined (reading 'subscribe')`), mounted once in
  `AppShell` and toggled globally with `Cmd/Ctrl+K`: search-filtered navigation (global nav, plus
  the current project's nav section when inside one — both now shared from `lib/nav.ts` rather
  than living only in `AppShell`), theme switching, and sign-out. `apps/web/src/test/setup.ts`
  gained `matchMedia`/`ResizeObserver`/`scrollIntoView` stubs jsdom doesn't implement, needed by
  `next-themes` and `cmdk` respectively — any future test that mounts either will need them too, so
  they live in the shared setup rather than per-test. The landing page (already built in Phase 9)
  lost its stale "MVP-1" badge and gained a one-line elevator pitch; a real Lighthouse accessibility
  run (acceptance 3) has not been executed in this environment — a manual pass (heading hierarchy,
  landmark regions, `aria-hidden` decorative icons, accessible link/button names) found nothing
  obviously wrong, but this is the one acceptance criterion this phase does not claim to have
  verified, consistent with this project's practice of stating a gap rather than a false claim.
  Phase 19 (deployment and cloud mode) built the second `ContextBridgePort` implementation PLAN
  §4.3 always planned for: `packages/core/contextbridge_core/remote.py`'s `RemoteContextBridge`,
  an HTTP client for the REST API — transport only, serializing arguments, calling the matching
  route with a bearer API token, and parsing the response back into the exact same DTOs
  `LocalContextBridge` returns. It lives at the top of `contextbridge_core` next to `local.py`
  (not under `services`/`infra`), so `cli`/`mcp-server` may import it directly — no import-linter
  contract forbids `contextbridge_core.remote` — the same allowlist reasoning `credentials.py` and
  Phase 19's own new `git_snapshot.py` already document. A **shared contract test suite**
  (`tests/contract/`, acceptance 1) parametrizes the same test bodies over both implementations —
  `RemoteContextBridge` backed by `httpx.ASGITransport`/Starlette's `TestClient` pointed straight
  at the same in-process app the "local" case uses, so this needs no real server or network I/O —
  covering projects, the context engine (commit/diff/restore/changes), sessions, a full
  import-through-apply-proposal flow, handoffs/export, conflicts, and Git (deliberately excluding
  only the `origin` field, since PLAN §11.2 makes that difference real, not a bug). Every
  browser-session-shaped port method (local sign-in links, password login/register/refresh/logout,
  and the two low-level token-validation methods the REST layer calls internally) has no bearer-
  token equivalent and raises a clear "not available through a remote connection" error instead of
  faking one — a human mints the token from the signed-in web UI (`POST /auth/tokens`, already
  built in Phase 13) and hands it to `cb`/MCP, the same bootstrap story local-mode MCP already
  has. `update_context_from_agent`/`apply_auto_changes` (MCP-only) are two more such stubs: PLAN
  §15's own diagram routes cloud MCP traffic through Streamable HTTP straight into the API
  server's *own* in-process `LocalContextBridge` (`/mcp` mounted alongside the REST routes), never
  through a second network hop via `RemoteContextBridge` — so building that mount is the one Build
  item this phase does not claim to have finished (see the callout below).
  `deps.get_actor` now accepts an `Authorization: Bearer <token>` header (via
  `port.authenticate_token`) alongside the existing session cookie — the mechanism every one of
  `RemoteContextBridge`'s real calls authenticates with; a request carrying neither is
  unauthenticated, one carrying the cookie is trusted over the header if somehow both are present.
  **Git is the one place cloud mode's Local and Remote implementations genuinely differ in
  substance, not just transport** (PLAN §11.2, R3: "the server never runs git"). A new
  `GitSnapshotUpload` schema (`schema/live.py`) and top-level `contextbridge_core/git_snapshot.py`
  (a thin, adapter-importable wrapper around the *same* safety-audited `infra.git.GitRunner` local
  mode already uses — no duplicated "run git safely" logic) let `RemoteContextBridge.sync_git`
  collect a snapshot *locally*, on whatever machine `cb` runs on, then upload it through a new
  port method, `record_git_snapshot`, to a new route, `POST .../git/snapshots`
  (`GitService.record_snapshot`, sharing a `_store_and_summarize` helper `sync()` was refactored
  to use too, so the two paths convergence at exactly the point PLAN's "single writer" spirit
  wants them to). The upload carries no `findings` field — the server always computes those itself
  from the uploaded facts, so an upload can never inject a finding — and `record_snapshot` never
  even reads `project.repo_path` for its own missing-important-file check, unlike `sync`, which
  does (acceptance 3, `tests/api/test_git.py`'s `test_snapshot_upload_ignores_repo_path...`).
  `GitService.sync` itself now refuses outright in cloud mode (`mode="cloud"` threaded in from
  `LocalContextBridge.__init__`) rather than merely lacking a `repo_path` to use — a real,
  testable "cloud mode never runs Git server-side" guard, not just an emergent side effect of no
  caller ever wiring one up (`test_cloud_mode_refuses_to_run_git_server_side_but_still_accepts_
  uploads`). `cli/contextbridge_cli/binding.py`'s `open_bridge()` is now mode-aware: local mode
  builds a `LocalContextBridge` exactly as before; cloud mode reads `CONTEXTBRIDGE_API_URL`/
  `CONTEXTBRIDGE_API_TOKEN` (the same env-var bootstrap style `CONTEXTBRIDGE_PROJECT` already
  used) and builds a `RemoteContextBridge`, refusing clearly if either is unset; `owner_actor()`
  returns a placeholder `Actor` for the remote case since `RemoteContextBridge` never reads it.
  Two command modules (`context_cmds.py`'s `cb changes`, `mcp_cmds.py`'s `cb mcp install`) read
  `bridge.settings.data_dir` for their own local bookkeeping (`cli_state`'s "last seen version",
  `credentials.toml`) — a `LocalContextBridge`-only attribute — and now read a fresh
  `CoreSettings().data_dir` instead, since that bookkeeping is about *this machine*, not about
  which bridge implementation is running; `cb mcp install` itself remains a local-mode-shaped
  command (it wires up a stdio launcher for a Claude Code running on this same machine) and was
  not otherwise made cloud-aware.
  Production settings validation (acceptance 4, PLAN's own "the app refuses to start with a
  default secret or with debug on"): a new `ApiSettings.debug` field (wired into
  `FastAPI(debug=...)`, previously always `False` with no way to turn it on) and
  `manage.py`'s `validate_production_settings`, called from `serve()` exactly where
  `check_bind_host` already is (not from `create_app()`, which every cloud-mode test — including
  ones that deliberately use insecure settings to test *other* things — also calls) — refuses to
  start in cloud mode with debug on, insecure cookies, or a non-HTTPS `CB_API_PUBLIC_URL`. There
  is no default-secret value anywhere in this codebase to accidentally reuse, so "no default
  secret" was already structural (`CoreSettings._check_secret`, Phase 3/16); this closes the
  combinatorial half — HTTPS and secure cookies specifically have to hold *together*.
  Acceptance (2)'s "deployed stack passes a smoke test" is `tests/api/test_cloud_smoke.py`: the
  full register → project → import → handoff journey against a cloud-mode-configured app through
  the real HTTP stack — the closest this suite gets to a genuinely deployed instance without a
  live network and TLS terminator in front of it. `docker/api.Dockerfile` (multi-stage; the
  runtime image installs only `contextbridge-core` + `contextbridge-api`, never `cli`/
  `mcp-server`, and deliberately has no `git` binary at all — cloud mode never runs it, so the
  image that can't is one more guarantee on top of the code-level refusal above), `render.yaml`
  (a Render Blueprint: the API as a Docker web service plus a managed Postgres database — Neon
  works equally well per PLAN §4.5, swap one `CB_DATABASE_URL` secret for it), and
  `apps/web/vercel.json` (the SPA, with a catch-all rewrite to `index.html` for client-side
  routing) round out the Build list. **One real, easy-to-miss deployment requirement is called out
  explicitly in `render.yaml`'s own comments, not left implicit:** the session cookie is
  `SameSite=Strict` (PLAN R11), so the browser only attaches it to a request whose page shares the
  API's *registrable domain* — Render's default `*.onrender.com` and Vercel's default
  `*.vercel.app` are unrelated domains and would silently break sign-in; both services need custom
  domains under one shared domain (e.g. `app.` and `api.` subdomains of the same domain) before a
  deploy is actually done, not just live.
  **Honestly not built this phase:** the MCP Streamable HTTP endpoint (`/mcp` mounted on the API
  server, PLAN §15's own diagram). Building it properly means either moving the tool/resource/
  prompt definitions Phase 13 built in the `mcp-server` adapter into a shared location both
  `apps/api` and `mcp-server` could import, or accepting real duplication between the stdio and
  HTTP transports — import-linter's "adapters are independent of each other" contract forbids
  `apps/api` importing `contextbridge_mcp` directly, and neither option is a change to make
  speculatively, under time pressure, without the user's say on which tradeoff they want. None of
  Phase 19's four acceptance criteria actually test MCP-over-HTTP, so this is stated as a gap here
  rather than built halfway — the same "document the limit, don't hide it" practice `MCP.md`'s own
  host-compatibility table and Phase 18's Lighthouse gap already follow.
  Phase 20 (documentation and portfolio) closed out Final Polish with new top-level docs, real
  screenshots, and metrics measured on this exact codebase, not estimated. New files:
  [ARCHITECTURE.md](ARCHITECTURE.md) (a layer-by-layer tour with two Mermaid diagrams, citing
  PLAN sections/ADRs/tests for every structural claim), [API.md](API.md) (grouped by resource,
  generated from `apps/web/openapi.json` — 56 paths, 69 operations), [CONTRIBUTING.md](CONTRIBUTING.md)
  (setup, architecture rules, conventions, test layout, PR expectations), and a root `LICENSE`
  (MIT — the landing page already advertised "open source" with nothing backing it, so this closes
  a real gap rather than adding one speculatively). `docs/screenshots/` holds seven real PNGs and
  one GIF, all captured from the actual running app against the seeded SentinelPay project — not
  mockups: a throwaway headless Chromium (Playwright, installed only in the scratch directory this
  session used, never added to the project's own dependencies) was scripted to sign in through the
  real one-time-link flow and screenshot the dashboard, overview, context, Git, handoffs, and
  versions pages; the GIF is five of those frames assembled with Pillow (also scratch-only) since
  the ffmpeg binary Playwright bundles is a stripped build with no `gif`/`palettegen` filters.
  Metrics in the README are all regenerable by the command printed next to them: 694 tests (640
  Python via `pytest --collect-only`, 54 web via `vitest run`), 88% Python line coverage (a new
  pinned dev-only dependency, `pytest-cov==7.1.0`, added to `requirements/dev.txt` +
  re-locked into `constraints.txt` — not a production dependency), and a real 38% handoff token
  reduction (851 vs. 1,377 `heuristic_v1`-estimated tokens) reproduced by re-running `make seed`
  from scratch, not read off a stale number. `make openapi` was re-run for the first time since
  Phase 19 added `POST /git/snapshots` — the checked-in `apps/web/openapi.json` and generated
  `schema.d.ts` had silently drifted from the live schema for one release; both are now current
  (confirmed with a clean `tsc --noEmit`).
  **A real bug was found and fixed while verifying this phase's own acceptance criterion**
  ("a fresh-clone quickstart takes ≤10 commands, verified from a clean checkout"): actually cloning
  the repo fresh and running `make setup` produced a `.env` that made the local dev server
  unreachable — `curl /health` returned `HOST_NOT_ALLOWED`. Phase 19's `.env.example` had added a
  "Cloud mode only" section with **non-empty placeholder values**
  (`CB_API_PUBLIC_URL=https://api.contextbridge.example.com`,
  `CB_API_ALLOWED_HOSTS=["api.contextbridge.example.com"]`, `CB_API_COOKIE_SECURE=true`) instead of
  leaving them empty the way every other cloud-only variable in the same file already does
  (`CB_JWT_SECRET=`, `CB_DATABASE_URL=`) — `ApiSettings`'s `env_ignore_empty=True` means an empty
  var is correctly ignored in favor of the local-safe default, but a non-empty one always wins, so
  a brand-new clone's local-mode server rejected its own `Host: 127.0.0.1` header and would have
  set a `Secure` cookie the browser refuses to send back over plain `http://`. This had been
  invisible because the developer's own long-lived `.env` predates Phase 19 and never picked up the
  new section (`make setup`'s `env` target never overwrites an existing `.env`) — only a genuinely
  fresh checkout, which the acceptance criterion itself demanded testing, could have surfaced it.
  Fixed by commenting out those four lines in `.env.example` with an explicit "leave empty for
  local mode" note; re-verified end to end afterward — fresh `.env`, `curl /health` → `200`, a real
  sign-in redirect with a correctly-scoped, non-`Secure` cookie, and `make dev-web`'s underlying
  `vite` command serving the app — before writing "verified" anywhere. `make check` was re-run
  clean after every change in this phase (lint, mypy --strict, import-linter, 622 pytest + 1
  skipped, web lint/typecheck/54 tests/build, gitleaks).
- **Post-Phase-20: the `.contextbridge.json` package-apply path** (previously a documented gap in
  both `CLAUDE.md`'s Phase 14 paragraph and `MCP.md`) is now built, closing the real scenario
  Phase 20's own README metrics only described: moving a project's content to a fresh deployment
  (e.g. local → cloud) that shares no database with the original. `domain/package_import.py`'s
  `package_content_to_extraction` converts a package's `ContextContent` into an `ExtractionResult`
  — the same pattern `domain/agent_changes.py` already uses for MCP — so the exact same §9 `merge`
  classifier reviews a restore as it would any import: a fresh project classifies everything AUTO;
  restoring into one that has since diverged correctly holds contradictions as REVIEW/CONFLICT,
  proven by importing a package whose decision value contradicts the destination project's own.
  Every text field is redacted (`domain/redact.py`) as it's converted, per PLAN §7.7's "every text
  field is re-scanned for injection and secrets" — `tests/domain/test_package_import.py` locks
  this down directly with a real secret in a task title and a decision reason. Only *active*
  decisions convert (a package's `content.decisions` carries the full supersede chain, and the
  merge classifier isn't built to replay history through candidates — that's what version restore
  is for); every other section converts regardless of status, matching what a snapshot restore
  should mean. `ImportService.import_package` is synchronous (no provider call, unlike a text
  import) and never creates an `imports` row — its `raw_bytes` could legitimately exceed that
  table's existing 2 MB `CHECK` constraint (packages are capped at 5 MB per §7.7, sized for the
  fuller metadata a package carries), so it follows the same `import_id=None` precedent MCP
  proposals already use rather than touching that constraint. New port method `import_package`
  (`POST /projects/{id}/imports/package`, wired in both `LocalContextBridge` and
  `RemoteContextBridge` — proven equivalent by a new `tests/contract/` case) backs a rewritten
  `cb import FILE [--yes|--validate-only] [--release-quarantine]`, reusing `save_cmds.py`'s
  `_interactive_review` rather than duplicating it. Verified for real, not just in tests: exported
  the actual local SentinelPay project via `cb export`, created a brand-new empty project, ran
  `cb import ... --yes`, and confirmed in the browser that all 6 tasks landed with their exact
  original statuses and the quality score came out within 1 point of the source project's.
- Deleting a session must follow ADR-015 item 5 (composite keys are NO ACTION).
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
  `observability`, `local`, `credentials`, and never domain/services/infra/ids directly.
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
