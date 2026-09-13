# Assumptions Register: Phase 1 Results

| | |
|---|---|
| Checked | 2026-09-11 |
| Environment | macOS 26 (Darwin 25.6), Python 3.12.14, git 2.50.1 (Apple Git-155), mcp 2.2.0, pydantic 2.13.5, SQLAlchemy 2.0.52, tiktoken 0.14.0 |
| Legend | ✅ verified · ✏️ verified, and the plan was **corrected** · ◐ partly verified (the remainder has an owner phase) · ⏳ deferred by design (cannot be verified before its phase) |

Every item below was verified against a primary source **or** by running code (a spike) on this machine. Spikes ran in a disposable virtual environment and are summarized here, so the results are reproducible.

| ID | Assumption (PLAN §22) | Result | Evidence | Plan impact |
|---|---|---|---|---|
| A1 | The official MCP Python SDK is `mcp` with the FastMCP API and needs Python ≥ 3.10 | ✏️ | PyPI: **v2.2.0, released 2026-09-07, `Requires-Python >=3.10`**. The v2 SDK **renamed FastMCP to `MCPServer`** (`from mcp.server.mcpserver import MCPServer`), and `import mcp.server.fastmcp` fails with a migration hint. v1.x receives only fixes. The spike installed and ran v2.2.0 on Python 3.12 | Pin `mcp>=2.2,<3`. Replace every "FastMCP" in the plan with `MCPServer` (ADR-009) |
| A2 | Tools can declare output schemas and return structured content | ✅ | Spec 2026-07-28 (Tools): `outputSchema`, and `structuredContent` "can be any JSON value". Spike: a tool returning a Pydantic `Task` model produced `outputSchema` and `structured_content={'id': 'task_1', 'title': 'WebSocket alerts'}` | Tools return Pydantic models |
| A3 | Tool annotations exist and are respected by some hosts | ✅ ✏️ | The SDK's `ToolAnnotations` fields are `title`, `read_only_hint`, `destructive_hint`, `idempotent_hint`, `open_world_hint`, and the spike saw `read_only_hint=True` on the wire. The spec says clients **"MUST consider tool annotations to be untrusted unless they come from trusted servers"** | Annotations are hints only; security never depends on them |
| A4 | Streamable HTTP is current and HTTP+SSE is deprecated | ✅ ✏️ | Confirmed. **Spec 2026-07-28 also made MCP stateless**: the `initialize` handshake is removed, protocol sessions and `Mcp-Session-Id` are removed, every request carries `_meta` with the protocol version, and cross-call state uses "explicit, server-minted handles passed as ordinary tool arguments". The Logging feature is deprecated ("log to stderr"). SDK v2 speaks 2025-11-25 and 2026-07-28 | Our `start_session` → `session_id` handle already matches the stateless pattern. All logging goes to stderr |
| A5 | Tool failures are returned as results with `isError` | ✅ | Spec: execution errors are reported "in tool results with `isError: true`". Protocol errors use JSON-RPC errors. SDK v2: `raise ToolError(...)` gives `is_error=True` (spike). Raising `MCPError` gives a top-level JSON-RPC error | Domain errors map to `ToolError` |
| A6 | Plain bearer tokens are acceptable for HTTP MCP when self-hosting | ✏️ **false as stated** | Authorization spec: "Implementations using an HTTP-based transport SHOULD conform to this specification". That means an OAuth 2.1 resource server, Protected Resource Metadata (RFC 9728, **MUST**), audience-bound tokens, and "Access tokens MUST NOT be included in the URI query string". For **stdio**: "SHOULD NOT follow this specification, and instead retrieve credentials from the environment". Streamable HTTP: servers **MUST** validate `Origin` (403) and **SHOULD** bind to 127.0.0.1 locally | stdio design unchanged (credentials from the local environment). **Remote MCP needs spec-conformant OAuth**, using the SDK's `token_verifier`/`AuthSettings`, or it is not shipped (ADR-009, P19) |
| A7 | Host support matrix | ◐ | **Claude Code** ✅: stdio and HTTP; "SSE (deprecated; use HTTP instead)"; scopes local/project/user; project scope lives in `.mcp.json`. Resources via `@server:uri` and prompts as `/mcp__server__prompt` ⚠️ come from a secondary summary, so the P13 manual trial confirms them. **Cursor** ✅: `.cursor/mcp.json` or `~/.cursor/mcp.json`; stdio, SSE and Streamable HTTP; "supports Tools, Prompts, Resources, and Roots". **VS Code** ✅: `.vscode/mcp.json`; tools, resources and prompts in agent mode. **Codex CLI** ✅: `mcp_servers` in `~/.codex/config.toml` or project `.codex/config.toml` (trusted projects). **Gemini CLI** ✅: `mcpServers` in `settings.json`; stdio, SSE and Streamable HTTP. **ChatGPT** ✏️: "developer mode" MCP apps for **Business and Enterprise/Edu on ChatGPT web**; remote servers only, optionally via Secure MCP Tunnel. **Claude Desktop** ⏳: not verified in P1; verified in P13 and not claimed before then | `cb mcp install` supports only verified clients. ChatGPT users default to copy-prompt |
| A8 | Claude Code's project MCP config (`.mcp.json`) is meant to be committed | ✅ | Docs: "Check `.mcp.json` into version control". It supports `${VAR}` and `${VAR:-default}` expansion in `command`, `args`, `env`, `url`, `headers` | Confirms R14: never write tokens into `.mcp.json` |
| A9 | `tiktoken` downloads encodings on first use | ✅ | tiktoken 0.14.0 source: `cl100k_base` loads from `https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken`, cached in `TIKTOKEN_CACHE_DIR`, then `DATA_GYM_CACHE_DIR`, then the temp directory | Offline heuristic estimator by default (ADR-011) |
| A10 | The §11.1 git flags exist and neutralize fsmonitor, hooks, textconv and external diff | ✅ ✏️ | **Canary spike** (repo config sets `core.fsmonitor`, `diff.external`, `diff.<drv>.textconv`, `filter.<drv>.clean`, each pointing at a script that creates a canary file). Results are in the table below. **Finding:** with the base flags, `git diff` **still ran the repo-defined clean filter**. Adding per-driver `-c filter.<drv>.clean= … required=false` stopped it, and the output stayed correct | Scope-aware filter neutralization added to ADR-007; the canary becomes an automated P10 test |
| A11 | shadcn/ui, Tailwind and Vite version pairing | ✅ | shadcn Vite guide: **Tailwind v4 with `@tailwindcss/vite`**, React + TypeScript Vite template, `shadcn@latest init`, and an `@/*` path alias in both `tsconfig.json` and `tsconfig.app.json`. The React major version is not stated, so it is pinned in P2 | P2 scaffold follows this guide (we use `npm`/`npx` instead of `pnpm`) |
| A12 | Vendor prompting guidance supports the §12.5 layouts | ✅ | Anthropic: "Use XML tags to structure your prompts". OpenAI: Markdown headings recommended, and XML "also perform[s] well". Google (Gemini): "XML-style tags … or Markdown headings are effective", used consistently | Renderers as planned; no performance claims (ADR-008) |
| A13 | Which agents automatically load which instruction files | ✅ ✏️ | See [landscape.md §C2](landscape.md#c2-repository-instruction-files). Notably, **Claude Code reads `CLAUDE.md`, not `AGENTS.md`** | Roadmap item only |
| A14 | Competitor claims C1–C6 | ✅ ✏️ | [landscape.md](landscape.md): 3 corrections (Claude project-scoped memory, Gemini cross-platform memory import, Zep temporal provenance) and 1 removal (C5 specifics) | §3 differentiation wording replaced |
| A15 | Partial indexes and composite FKs work on SQLite and Postgres | ✅ | **SQLite ✅ spike (P1):** a partial unique index `(project_id, key) WHERE status='active'` allowed superseded + active rows, and a second active row was rejected (`UNIQUE constraint failed`). A composite FK `(project_id, related_task_id) → tasks(project_id, id)` rejected a cross-project reference (`FOREIGN KEY constraint failed`, with `PRAGMA foreign_keys=ON`). **PostgreSQL 16 ✅ (P4):** the Alembic baseline creates the same rules, and `tests/db/test_constraints.py` passes on both databases in CI (second active decision per key, cross-project references, one owner, one local owner, one open conflict per fingerprint) | SQLite needs `PRAGMA foreign_keys=ON` on every connection: set in `infra/db/engine.py` and tested. See ADR-015 |
| A16 | Current Anthropic and OpenAI model IDs and structured-output features | ◐ ✏️ | **Anthropic ✅** (Claude API reference skill; model table cached 2026-06-24): Python SDK `anthropic`; default model `claude-opus-5`; structured outputs via `output_config: {format: …}` or `client.messages.parse()`; **sampling parameters (`temperature`/`top_p`/`top_k`) are removed on current models and return a 400**; handle `stop_reason: "refusal"`, and server-side refusal fallbacks are recommended for Opus 5. **OpenAI-compatible:** verified in P6 | "temperature 0" removed from the plan (ADR-014) |
| A17 | Homebrew `python@3.12` installs cleanly on macOS 26 | ✅ | `/opt/homebrew/bin/python3.12` → Python 3.12.14 | — |
| A18 | The §9.4 similarity thresholds give sensible results | ⏳ | Needs ≥ 50 labelled candidate pairs, which only exist once extraction fixtures exist. Calibrated in P11, with golden tests | Not a Phase 1 blocker |

## A10 canary detail (git 2.50.1)

| Command | fsmonitor | textconv | external diff | filter |
|---|---|---|---|---|
| `git status` (unprotected) | 🔥 fired | — | — | — |
| `git diff HEAD` (unprotected) | 🔥 | — | 🔥 | 🔥 |
| `git diff HEAD --no-ext-diff` (unprotected) | 🔥 | 🔥 | — | 🔥 |
| Protected `status --porcelain=v2 --branch -z` | none | none | none | none |
| Protected `diff --numstat --no-ext-diff --no-textconv HEAD` | none | none | none | **🔥 fired** |
| Protected `log --format=%H -z --name-only` | none | none | none | none |
| Protected + per-driver filter neutralization, `status` | none | none | none | none |
| Protected + per-driver filter neutralization, `diff` | none | none | none | none |

"Protected" means `-c core.hooksPath=/dev/null -c core.fsmonitor=false -c diff.external= -c core.pager=cat -c log.showSignature=false --no-optional-locks`.

## Summary

- **15 of 18 fully resolved** (✅ or ✏️). A15 was closed in Phase 4.
- **2 partly resolved**, each with an owner phase: A7 (Claude Desktop, and Claude Code resources/prompts, in P13), A16 (OpenAI-compatible in P6).
- **1 deferred by design:** A18 (P11).
- **Corrections carried into the plan:** PLAN §25 and ADRs 007, 009, 013, 014; PLAN §26 and ADR-015 (Phase 4).
