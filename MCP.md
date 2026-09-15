# ContextBridge MCP server

See also: [ARCHITECTURE.md](ARCHITECTURE.md) for how this adapter fits the rest of the system, and
[API.md](API.md) for the REST surface a cloud-mode deployment exposes alongside it.

`contextbridge-mcp` is a local, stdio [MCP](https://modelcontextprotocol.io) server. Each process
is bound to exactly one project (PLAN §15.3) — it never asks you which project to use, because the
tools have no parameter to name one with.

## Install

```bash
cb mcp install --project <slug>
```

(equivalently, `python -m contextbridge_cli.mcp_install --project <slug>` — both call the same
`install()` and behave identically; the standalone form predates the full `cb` CLI, built in
Phase 13 ahead of it, and still works for scripts written against it.)

This mints a project-scoped API token (permission `propose` by default; pass `--permission read`
for a read-only agent), stores it in `~/.contextbridge/credentials.toml` (mode 0600, keyed by
project id — **never** written into the host config below), and writes:

- `<repo>/.mcp.json` — `{"mcpServers": {"contextbridge": {"command": "contextbridge-mcp", "args": ["--project", "<slug>"]}}}`
- `<repo>/.contextbridge/project.toml` — `project_id`/`slug`, so binding also resolves by walking up
  from the working directory, with no `--project` argument needed.

Only clients verified below are accepted by `--client` (default `claude-code`); everything else is
told the two config values to enter by hand.

## What it exposes (PLAN §15.5-15.7)

- **12 tools**: 7 read-only (`get_project_context`, `get_current_task`, `get_project_state`,
  `get_decisions`, `get_failed_attempts`, `get_recent_changes`, `get_context_diff`) and 5 that
  write (`start_session`, `end_session`, `update_context`, `save_context`, `create_handoff`).
- **6 resources**: `contextbridge://project/context`, `.../context.json`, `.../decisions`,
  `.../failures`, `.../handoff/latest` (a placeholder until "Publish for MCP" ships — see below),
  and the templated `.../versions/{number}`.
- **2 prompts**: `resume_project`, `end_of_session_save`.

`update_context` and `save_context` never overwrite a decision, reopen a done task, or drop a
constraint on their own: every change is classified by the same §9 `merge` rules an import uses,
and only a clean `AUTO`-class addition can auto-apply — and only if the project has turned
`mcp_auto_apply` on (`PATCH /projects/{id}/mcp-auto-apply`, owner-only). Everything else — a
possible duplicate, a status conflict, a reopened task without an explicit signal — sits as a
pending proposal for a human to review, exactly like an import.

"Publish for MCP" (`POST/DELETE /projects/{id}/handoffs/{hid}/publish`) shipped in Phase 15 —
`contextbridge://project/handoff/latest` now serves the published handoff's real content, falling
back to a placeholder only when nothing has been published yet. The `.contextbridge.json` package
import path (`cb import`, `POST /projects/{id}/imports/package`) shipped in Phase 20 — restoring
or migrating a project's content from an export, through the same merge classifier and proposal
review every other import uses (never a direct write). See [API.md](API.md) for the route.

## Security

- Read/write are enforced by the token's own permission (`read` or `propose` — an MCP token can
  never hold `write`/`admin`, enforced by a database `CHECK` constraint) intersected with the
  owning user's actual project role, re-checked on every call — a revoked or narrowed token loses
  access immediately, mid-session.
- Startup refuses to run without a resolvable project, with a revoked/expired token, or with a
  token whose stored scope doesn't match the bound project (integration-tested: `tests/mcp/`).
- Every read tool's text comes from the same redacted, data-framed render a handoff uses — a
  secret typed into a title is never returned. `get_recent_changes`/`get_context_diff` return a
  structural summary (item ids, which fields changed) rather than the raw before/after values,
  for the same reason.
- Rate limits: `save_context` 20/hour and `update_context` 60/hour per token (core-side, PLAN
  §15.4); reads 600/hour (server-side, one process = one project = one token).
- stdout carries protocol messages only — all logging goes to stderr
  (`tests/mcp/test_server.py::test_security_nothing_but_protocol_messages_reach_stdout`).

## Host compatibility

Checked 2026-09-15, `mcp` SDK v2.2.0 (ADR-009), spec 2026-07-28.

| Host | Status | Notes |
|---|---|---|
| Claude Code (stdio) | ◐ Automated only | Every tool, resource, and prompt is exercised over stdio by the official SDK's own client (`tests/mcp/test_server.py`) — protocol-level behavior is verified. The PLAN §19 Phase 13 acceptance (4) manual trial ("configure the server, ask 'what is the current task?', confirm the answer comes from the tool") has **not yet been run against the real Claude Code app** and should be recorded here once it has. |
| Claude Desktop | ⏳ Not verified | No trial run yet. |
| Cursor | ⏳ Not verified | `.cursor/mcp.json` format differs from Claude Code's `.mcp.json`; `cb mcp install` does not generate it yet — use the copy-paste config above. |
| VS Code (Copilot agent mode) | ⏳ Not verified | Same as Cursor: copy-paste config only. |
| Codex CLI, Gemini CLI | ⏳ Not verified | Copy-paste config only. |
| ChatGPT / Gemini web apps | Not applicable | Stdio only in this phase; these need a remote server (Final Polish). |

`cb mcp install --client <name>` writes a host's config file only when that host's file *format* is
confirmed (research citation, not a live trial): currently Claude Code's `.mcp.json`
(`docs/research/assumptions.md` A7/A8). That is separate from the *host compatibility* status
above, which needs an actual trial — Claude Code's own row is still ◐ until the manual trial in
PLAN §19 Phase 13 acceptance (4) has been run and recorded here. Every other client gets the two
config values printed for manual entry, never a guessed file format.
