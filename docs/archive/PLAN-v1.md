# ContextBridge — Architecture & Implementation Plan

> "Move your work, not your explanation."
> GitHub stores your code. ContextBridge stores what your AI agents know about your project.

Status: **Phase 0 — Planning (no code yet)**

---

## 1. Understanding of the Problem

Developers now spread a single project across several AI agents (Claude, ChatGPT/Codex, Gemini, Cursor, Copilot). Each agent keeps its own private context: the conversation, what it decided, what it tried. When the developer switches agents, because of context or token limits, model quality, cost, or preference, that knowledge stays locked in the old agent.

The developer then becomes the **human context bus**. They re-explain:

| Lost knowledge | Cost if lost |
|---|---|
| What the project is / goal | Agent guesses wrong scope |
| What is done | Agent redoes or overwrites work |
| Decisions + *why* | Agent reverses good decisions |
| Failed approaches | Agent re-suggests them (wastes hours) |
| Current bugs / current task | Agent works on the wrong thing |
| Repo reality | Agent trusts stale claims ("auth is done") |

Root cause: **the AI model owns the context, not the project.** The fix is to move ownership to the project, stored in a portable, structured, versioned form that any agent can read.

The problem has three parts:
1. **Capture**: get knowledge out of a conversation (long, noisy, possibly hostile text).
2. **Maintain**: keep it structured, merged, versioned, conflict-aware, and checked against Git.
3. **Deliver**: hand it to the next agent in a compact form it can use (a prompt, a file, or MCP).

---

## 2. Refined Product Definition

**ContextBridge is a local-first, versioned project-knowledge store for AI-assisted development.** It extracts structured knowledge from AI conversations, keeps it in sync with the Git repository, and serves it to any AI agent through handoff prompts, portable files, or MCP.

Three surfaces over one core:

| Surface | User | Purpose |
|---|---|---|
| **Web dashboard** | Developer (visual) | Inspect, edit, diff, validate, and hand off context |
| **CLI** (`contextbridge` / `cb`) | Developer (terminal) | Fast workflow: `save`, `status`, `handoff`, `diff` |
| **MCP server** | AI agents | Agents read and write context directly |

Product principles:
- **Sits above agents.** It does not replace agents. Agents are the workers; ContextBridge is the shared memory.
- **Git is the source of truth for code.** ContextBridge is the source of truth for *knowledge about* the code. We never copy source files into the DB.
- **Structured, not summarized.** Every fact has a type, priority, source, and history.
- **Never silently overwrite.** Contradictions become explicit conflicts.
- **Imported text is data, never instructions.**
- **Local-first.** Everything works offline on SQLite with no LLM key (heuristic extraction fallback). Cloud mode is optional.

---

## 3. What Existing Solutions Do

| Category | Examples | What they do | Gap |
|---|---|---|---|
| Built-in agent memory | ChatGPT Memory, Claude Projects, Gemini Gems | Per-vendor memory and project files | Locked to one vendor, not versioned, not Git-aware |
| Repo instruction files | `CLAUDE.md`, `AGENTS.md`, `.cursorrules`, `.github/copilot-instructions.md` | Static instructions checked into the repo | Hand-written, static, no task state, no failure memory, no diffs |
| Handoff/summary prompts | "Summarize this chat for another AI" | One-off text blob | Unstructured, lossy, no merge, no versioning, can't be queried |
| Memory layers / MCP memory servers | Mem0, Zep, the MCP "memory" reference server, knowledge-graph servers | Generic long-term memory (facts, entities, vectors) | Not project-shaped: no tasks, decisions with reasons, failures, or Git verification |
| Session exporters | Chat export extensions | Dump raw transcripts | No extraction, huge token cost |

> Note: this landscape changes quickly. We verify details during Phase 1 and cite only what we confirm.

---

## 4. How ContextBridge Differentiates

1. **"Git for AI Context"**: every change creates an immutable **context version** with a semantic diff (e.g. "+2 decisions, 1 task completed, architecture modified") rather than a text diff.
2. **Failure Memory as a first-class entity**: rejected approaches carry a *reason* and a *do-not-repeat* flag that is always included in handoffs.
3. **Git verification**: context claims are checked against the real repo ("context says auth is complete, but `auth.py` has uncommitted changes").
4. **Conflict-aware merging**: new sessions merge into existing context; contradictions (PostgreSQL vs MongoDB) become **unresolved conflicts**, not overwrites.
5. **Priority-aware compression**: handoffs fill a token budget by priority (CRITICAL first), which is different from simply shortening text.
6. **Quality score + handoff validation**: a transparent score that shows *why* context is weak before you hand it off.
7. **Multi-agent timeline**: which agent contributed which knowledge, and when.
8. **Three delivery channels** (prompt, `.contextbridge.json` file, MCP) from one core.
9. **Prompt-injection-aware ingestion**: imported conversations are fenced, scanned, and never able to steer the system.

---

## 5. Complete System Architecture

A **modular monolith**: one FastAPI backend process, with clearly separated internal modules. The CLI and MCP server are thin clients of the same core library, so logic is never duplicated.

```mermaid
flowchart TB
    subgraph Clients
        WEB[Web Dashboard<br/>React + Vite + TS]
        CLI[CLI<br/>Typer]
        AGENT[AI Agents<br/>Claude Code / Desktop, Cursor, others]
    end

    AGENT -->|MCP stdio / Streamable HTTP| MCP[MCP Server<br/>official Python SDK]
    WEB -->|REST + WebSocket| API[FastAPI API layer]
    CLI -->|REST| API
    MCP -->|in-process service calls| CORE

    API --> CORE

    subgraph CORE[ContextBridge Core - Python package]
        CE[Context Engine<br/>schema, merge, conflicts]
        EX[Extraction Pipeline<br/>preprocess, chunk, LLM, validate]
        CMP[Compression + Token Estimator]
        VER[Versioning + Semantic Diff]
        GIT[Git Integration<br/>safe subprocess wrapper]
        HO[Handoff Engine<br/>target renderers + validation]
        QS[Quality Scorer]
        SEC[Security<br/>auth, sanitization, injection guard]
        LLM[LLM Provider Layer<br/>Anthropic / OpenAI / Heuristic]
        JOBS[Job Runner + Progress Events]
    end

    CORE --> DB[(PostgreSQL<br/>or SQLite in local mode)]
    GIT --> REPO[(Local Git repository)]
    LLM --> PROV[LLM APIs<br/>optional]
```

### Module responsibilities

| Module | Responsibility |
|---|---|
| **Context Engine** | Owns the canonical `ProjectContext` schema; applies edits; merges sessions; detects conflicts |
| **Extraction Pipeline** | Raw conversation → validated `ExtractionResult` (see pipeline below) |
| **LLM Provider Layer** | `LLMProvider` interface with `complete_json(schema, messages)`; implementations `AnthropicProvider`, `OpenAIProvider`, `HeuristicProvider` (no network, regex/keyword-based, used for offline and tests) |
| **Versioning** | Stores immutable snapshots; computes semantic diffs between any two versions |
| **Git Integration** | Read-only inspection (branch, status, log, diff stats) via allowlisted `git` subcommands |
| **Handoff Engine** | Validation checks → priority-budgeted selection → target-specific rendering (Claude/ChatGPT/Gemini/Cursor/Generic) → JSON/Markdown package |
| **Compression + Tokens** | Token estimation (`tiktoken` where available, char heuristic otherwise, always labeled "estimate") and budget packing |
| **Quality Scorer** | Weighted, explainable 0–100 score |
| **Security** | JWT auth, project-level authorization, rate limits, input sanitization, injection detection, audit log |
| **Job Runner** | Long tasks (extraction, sync, handoff) run as background tasks that emit progress over WebSocket |

### Extraction pipeline

```mermaid
flowchart LR
    A[Conversation input] --> B[Preprocess<br/>normalize roles, strip control chars]
    B --> C[Noise removal<br/>greetings, filler, duplicate code dumps]
    C --> D[Injection scan<br/>flag, never obey]
    D --> E[Chunking<br/>token-bounded, overlap]
    E --> F[LLM extraction per chunk<br/>JSON schema output]
    F --> G[Schema validation<br/>Pydantic, retry once]
    G --> H[Reduce chunks<br/>dedupe + ordering]
    H --> I[Conflict detection<br/>vs current context]
    I --> J[Merge proposal]
    J --> K[New context version]
    K --> L[Quality scoring]
    L --> M[Storage + audit]
```

Key design choice: extraction produces a **merge proposal** instead of writing directly. If there are no conflicts, it auto-applies. If there are conflicts, the version is created with conflicts marked `unresolved`, and the UI/CLI asks the user to resolve them.

### Request flow example: "Create Handoff"

```mermaid
sequenceDiagram
    participant U as Developer (Web)
    participant API as FastAPI
    participant H as Handoff Engine
    participant G as Git
    participant DB as DB
    U->>API: POST /projects/{id}/handoffs/validate
    API->>G: inspect repo (branch, status)
    API->>H: run checks (goal, task, next action, git sync)
    H-->>U: checks + warnings
    U->>API: POST /projects/{id}/handoffs {target: chatgpt, budget: 6000}
    API->>H: select by priority, render for target
    H->>DB: store handoff + token stats
    H-->>U: package (markdown, json, stats) via WS progress
```

---

## 6. Technology Choices and Justification

| Layer | Choice | Why |
|---|---|---|
| Backend | **Python 3.12 + FastAPI** | Async, automatic OpenAPI docs, Pydantic built in; Python is also the home of the MCP SDK and LLM SDKs |
| Validation | **Pydantic v2** | One schema powers API validation, LLM JSON output validation, and the portable file format |
| ORM / migrations | **SQLAlchemy 2.0 + Alembic** | Industry standard; works on both SQLite and PostgreSQL |
| Database | **PostgreSQL 16** (cloud/dev via Docker), **SQLite** (local mode) | Postgres gives JSONB, concurrency, and constraints. SQLite enables zero-setup local-first use. We avoid Postgres-only features in core queries, and JSON columns use SQLAlchemy's `JSON` type |
| LLM | **Provider abstraction** (Anthropic, OpenAI, Heuristic) | No vendor lock-in. The heuristic provider keeps the app usable and testable without keys |
| Tokens | **tiktoken** + fallback estimator | Good approximation; always shown as "≈ estimate" because each target model uses its own tokenizer |
| MCP | **Official `mcp` Python SDK (FastMCP API)** | Current standard. Supports stdio (local agents) and Streamable HTTP (remote) |
| Git | **Safe `subprocess` wrapper** around the `git` binary | No shell, arg lists only, allowlisted subcommands, timeouts, repo path validated. Fewer surprises than GitPython, which also shells out |
| CLI | **Typer + Rich** | Type-hinted commands, auto help, readable tables and colors |
| Frontend | **React 18 + TypeScript + Vite** | Fast dev loop, type safety |
| Styling/UI | **Tailwind CSS + shadcn/ui + Lucide** | Polished accessible primitives (Radix) we own as code; Linear/Vercel look |
| Data fetching | **TanStack Query** | Caching, loading and error states, refetch on WS events |
| Routing | **React Router** | Standard |
| Command palette | **cmdk** (via shadcn `Command`) | Raycast/Linear-style ⌘K |
| Diff/JSON view | Custom semantic diff components | Our diff is structural, not line-based |
| Auth | **JWT (access + refresh), bcrypt/argon2 password hashing**; **local mode = single implicit user + API token** | JWT is simple for an MVP SPA and CLI. Local mode skips passwords so the tool feels like `git`, not a SaaS login |
| Real-time | **FastAPI WebSockets** | Progress for extraction/sync/handoff without polling |
| Rate limiting | **slowapi** | Simple decorator-based limits on auth + LLM endpoints |
| Testing | **pytest + httpx**, **Vitest + React Testing Library** | Standard, fast |
| Packaging | **Docker Compose** (Postgres + API), `pip install -e .` for CLI | One-command dev environment |
| Deploy | **Vercel** (web), **Render or Fly.io** (API), **managed Postgres** (Neon/Render) | Free or cheap tiers, simple |

**Auth decision (as the spec asked):** JWT is fine for cloud mode. For **local mode** we recommend a **personal API token** stored in `~/.contextbridge/config.toml` (file mode 600). There is one user, so no password prompts, and the CLI and MCP server authenticate with the same token. Both modes share the same authorization code path.

---

## 7. Database Schema

Design idea: **normalized "live" tables** (tasks, decisions, and so on) make querying and editing easy. **Immutable `context_versions`** keep a full JSON snapshot per version, which makes diffs and history cheap and exact. Every live row points to the version that last changed it.

```mermaid
erDiagram
    users ||--o{ project_members : has
    projects ||--o{ project_members : has
    users ||--o{ api_tokens : owns
    projects ||--o{ agent_sessions : has
    projects ||--o{ context_versions : has
    projects ||--o{ context_items : has
    projects ||--o{ tasks : has
    projects ||--o{ decisions : has
    projects ||--o{ failed_attempts : has
    projects ||--o{ bugs : has
    projects ||--o{ project_files : has
    projects ||--o{ conflicts : has
    projects ||--o{ handoffs : has
    projects ||--o{ git_snapshots : has
    projects ||--o{ imports : has
    agent_sessions ||--o{ imports : produces
    imports ||--o{ llm_interactions : used
    context_versions ||--o{ handoffs : "packaged in"
    projects ||--o{ audit_logs : logs
```

| Table | Key columns | Notes |
|---|---|---|
| `users` | id (UUID), email (unique), password_hash (nullable in local mode), display_name, created_at | |
| `api_tokens` | id, user_id, name, token_hash, prefix, last_used_at, expires_at, revoked_at | Only the hash is stored. Used by CLI and MCP |
| `projects` | id, slug (unique per owner), name, description, goal, tech_stack (JSON), repo_path, github_url, current_version_id, current_agent, status, created_at, updated_at | |
| `project_members` | project_id, user_id, role (`owner`/`editor`/`viewer`) | PK (project_id, user_id). The authorization basis |
| `agent_sessions` | id, project_id, agent (`claude`/`chatgpt`/`gemini`/`cursor`/`copilot`/`other`), label, started_at, ended_at, summary | Powers the multi-agent timeline |
| `imports` | id, project_id, session_id, source_type (`paste`/`file`/`mcp`), raw_sha256, raw_token_estimate, clean_token_estimate, injection_flags (JSON), status, error | Raw text is **not stored by default** (privacy). Only a hash and stats are kept, with an opt-in to keep raw text |
| `context_versions` | id, project_id, number (1,2,3…), parent_id, snapshot (JSON), change_summary (JSON), source (`manual`/`import`/`mcp`/`merge`), session_id, author_user_id, quality_score, token_estimate, created_at | **Immutable.** Unique (project_id, number) |
| `context_items` | id, project_id, section (`requirement`/`constraint`/`current_state`/`architecture`/`environment`/`preference`/`next_action`), key, content, priority, status, source_session_id, created_in_version, updated_in_version, archived_at | Generic typed facts that don't need their own table |
| `tasks` | id, project_id, title, description, status (`pending`/`active`/`done`/`blocked`/`dropped`), priority, related_files (JSON), completed_at, source_session_id, version fields | |
| `decisions` | id, project_id, key (e.g. `database`), decision, reason, alternatives (JSON), status (`active`/`superseded`/`reverted`), superseded_by_id, priority, source_session_id, decided_at, version fields | `key` enables conflict detection |
| `failed_attempts` | id, project_id, attempt, result, reason, recommendation, do_not_repeat (bool), related_task_id, priority, source_session_id, version fields | |
| `bugs` | id, project_id, title, description, severity, status (`open`/`resolved`/`wontfix`), related_files (JSON), version fields | |
| `project_files` | id, project_id, path (relative), purpose, related_task_id, notes, last_seen_mtime, last_git_status, version fields | Path and metadata only. **No file contents** |
| `conflicts` | id, project_id, entity_type, entity_key, existing_value (JSON), incoming_value (JSON), incoming_session_id, status (`unresolved`/`kept_existing`/`accepted_incoming`/`merged`), resolved_by, resolved_at, version_id | |
| `handoffs` | id, project_id, version_id, source_agent, target_agent, format, budget_tokens, content_markdown, content_json (JSON), source_token_estimate, output_token_estimate, reduction_pct, quality_score, validation (JSON), created_by, created_at | |
| `git_snapshots` | id, project_id, branch, head_sha, head_message, ahead, behind, staged (JSON), unstaged (JSON), untracked (JSON), recent_commits (JSON), diff_stat (JSON), mismatches (JSON), taken_at | |
| `llm_interactions` | id, project_id, import_id, provider, model, purpose, input_tokens, output_tokens, latency_ms, status, error, created_at | Metadata only. **No prompt/response bodies by default** |
| `audit_logs` | id, user_id, project_id, action, entity_type, entity_id, ip, user_agent, metadata (JSON), created_at | Append-only |

"version fields" = `created_in_version`, `updated_in_version`, `archived_at`. Deleting a fact **archives** it, so history is never lost.

Why both `context_versions.snapshot` and live tables? Diffs between v3 and v7 are just a comparison of two JSON documents, with no event replay needed. Live tables give fast filtered queries ("all active decisions") and simple edit endpoints. A single service method, `ContextEngine.commit()`, writes both in one transaction, so they cannot drift apart.

---

## 8. Context Schema (canonical `ProjectContext`, v1.0)

This is defined once in Pydantic (`packages/context-schema`). A JSON Schema is exported from it for the frontend TypeScript types and the portable file format.

```jsonc
{
  "schema_version": "1.0",
  "project": {
    "name": "SentinelPay",
    "description": "AI-powered fraud detection platform",
    "goal": "Detect fraudulent card transactions in real time and alert analysts",
    "tech_stack": ["React", "FastAPI", "PostgreSQL", "Python", "scikit-learn"],
    "repository": { "path": "~/code/sentinelpay", "remote": "github.com/me/sentinelpay" }
  },
  "requirements":   [ { "id": "req_…", "text": "Alerts within 2s of scoring", "priority": "HIGH", "status": "active", "source": "sess_…" } ],
  "constraints":    [ { "id": "con_…", "text": "No PII in logs", "priority": "CRITICAL", "category": "security" } ],
  "current_state":  [ { "id": "cs_…", "text": "Scoring API works; alerts not wired to UI", "priority": "HIGH" } ],
  "architecture": {
    "summary": "React SPA → FastAPI → Postgres; Redis pub/sub for alerts",
    "components": [ { "name": "alert-service", "description": "…", "files": ["backend/websocket.py"] } ]
  },
  "tasks": [
    { "id": "task_…", "title": "Implement WebSocket alerts", "status": "active", "priority": "CRITICAL",
      "related_files": ["backend/websocket.py"], "completed_at": null }
  ],
  "next_actions":   [ { "id": "na_…", "text": "Add heartbeat + reconnect backoff", "priority": "CRITICAL" } ],
  "decisions": [
    { "id": "dec_…", "key": "database", "decision": "Use PostgreSQL", "reason": "Concurrent transaction processing",
      "alternatives": ["SQLite"], "status": "active", "priority": "HIGH",
      "decided_at": "2026-09-01T10:00:00Z", "source": { "session_id": "sess_…", "agent": "claude" } }
  ],
  "failed_attempts": [
    { "id": "fail_…", "attempt": "Poll /alerts every 5s", "result": "rejected",
      "reason": "High latency and wasted requests", "recommendation": "Do not repeat; use WebSockets",
      "do_not_repeat": true, "priority": "HIGH" }
  ],
  "bugs":            [ { "id": "bug_…", "title": "Frontend reconnect loop", "severity": "high", "status": "open", "related_files": ["frontend/src/hooks/useAlerts.ts"] } ],
  "important_files": [ { "path": "backend/websocket.py", "purpose": "WS alert fan-out", "related_task": "task_…" } ],
  "environment":     { "runtime": { "python": "3.12", "node": "20" }, "services": ["postgres", "redis"], "env_vars": ["DATABASE_URL", "REDIS_URL"] },
  "preferences":     [ { "text": "User prefers small PRs and typed code", "priority": "LOW" } ],
  "conflicts":       [ { "id": "cfl_…", "entity": "decision:database", "existing": "PostgreSQL", "incoming": "MongoDB", "status": "unresolved" } ],
  "git_state":       { "branch": "feature/realtime-alerts", "head": "a1b2c3d", "dirty_files": 2, "synced_at": "…" },
  "meta": { "version": 4, "last_agent": "claude", "last_updated": "…", "quality_score": 88, "token_estimate": 3482 }
}
```

Improvements over the original spec schema:
- Every item has an **`id`**, which gives stable diffs (the diff can tell "modified" from "removed + added").
- **`priority`** (`CRITICAL | HIGH | MEDIUM | LOW`) and **`source`** (session + agent) on every item.
- Tasks are one list with a `status` instead of three separate lists. `completed/active/pending` are just views of it.
- `decisions.key` gives a semantic slot ("database", "auth-method") used for **conflict detection**.
- Explicit `conflicts` and `preferences` sections.
- `env_vars` stores **names only, never values.**

### Priority rules (defaults; the LLM may suggest a priority and rules can override it)

| Priority | Defaults |
|---|---|
| CRITICAL | Active task, open high/critical bugs, security constraints, next action, unresolved conflicts |
| HIGH | Active decisions, `do_not_repeat` failures, requirements, architecture summary, current state |
| MEDIUM | Completed tasks (recent), important files, environment, resolved bugs (recent) |
| LOW | Preferences, old completed tasks, superseded decisions, conversational detail |

---

## 9. API Architecture

REST under `/api/v1`, JSON only, Pydantic-validated, with OpenAPI docs auto-served at `/docs`. Errors use one envelope:

```json
{ "error": { "code": "REPO_NOT_FOUND", "message": "Unable to read repository. Verify that the configured repository path exists and is accessible.", "details": { "path": "~/code/x" } } }
```

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/tokens`, `DELETE /auth/tokens/{id}` |
| Projects | `GET/POST /projects`, `GET/PATCH/DELETE /projects/{id}`, `GET /projects/{id}/overview` (dashboard aggregate) |
| Context | `GET /projects/{id}/context` (current snapshot), `PATCH /projects/{id}/context` (structured edits → new version), `GET /projects/{id}/context/export?format=json\|markdown` , `POST /projects/{id}/context/import` (`.contextbridge.json`) |
| Versions & diff | `GET /projects/{id}/versions`, `GET /projects/{id}/versions/{n}`, `GET /projects/{id}/diff?from=3&to=5`, `POST /projects/{id}/versions/{n}/restore` (creates a new version, never rewrites history) |
| Entities | `GET/POST /projects/{id}/tasks`, `PATCH/DELETE /projects/{id}/tasks/{tid}`; same pattern for `decisions`, `failures`, `bugs`, `files`, `items` |
| Conflicts | `GET /projects/{id}/conflicts`, `POST /projects/{id}/conflicts/{cid}/resolve` |
| Ingestion | `POST /projects/{id}/imports` (conversation → returns `job_id`), `GET /projects/{id}/imports/{iid}` |
| Sessions | `GET/POST /projects/{id}/sessions`, `PATCH /projects/{id}/sessions/{sid}` , `GET /projects/{id}/timeline` |
| Git | `GET /projects/{id}/git` (live inspection), `POST /projects/{id}/git/sync` (snapshot + mismatch detection), `GET /projects/{id}/git/snapshots` |
| Handoffs | `POST /projects/{id}/handoffs/validate`, `POST /projects/{id}/handoffs` (generate + store), `GET /projects/{id}/handoffs`, `GET /projects/{id}/handoffs/{hid}`, `GET /projects/{id}/handoffs/{hid}/download?format=json\|markdown` |
| Insights | `GET /projects/{id}/quality`, `GET /projects/{id}/changes-since?since=<ts or version>` ("What changed while I was gone") , `GET /stats/token-savings` |
| Jobs / realtime | `GET /jobs/{job_id}`, `WS /ws?token=…` (subscribe to `project:{id}` channels; events: `job.progress`, `job.done`, `context.version_created`, `git.synced`) |
| Admin | `GET /projects/{id}/audit` |
| Health | `GET /health` |

Changes from the spec's API list:
- `/handoffs/generate` is folded into `POST /handoffs`, and `validate` gets its own endpoint so the UI can show checks before generating.
- `/sync` is renamed `/git/sync` for clarity.
- `/imports` is added as the explicit ingestion resource. It is long-running, so it returns a job ID and streams progress over WS.
- Every mutation that changes knowledge returns `{ "version": n, "change_summary": {…} }`.

---

## 10. MCP Architecture

**What MCP is, briefly:** the Model Context Protocol is an open standard that lets an AI app (the *host*, e.g. Claude Code, Claude Desktop, Cursor) connect to external *servers* that offer **tools** (functions the model can call), **resources** (read-only data the app can load), and **prompts** (reusable templates). Instead of copy-pasting a handoff, the agent asks ContextBridge directly.

```mermaid
flowchart LR
    subgraph Host[AI host app]
        M[Model] <--> C[MCP client]
    end
    C <-->|stdio JSON-RPC| S[contextbridge-mcp<br/>FastMCP server]
    C <-.->|Streamable HTTP + bearer token<br/>cloud mode| S
    S --> CORE[ContextBridge Core services]
    CORE --> DB[(DB)]
    CORE --> R[(Git repo)]
```

**Transports**
- **stdio (default, local mode):** the host launches `contextbridge-mcp` as a subprocess. Nothing listens on the network. Auth is the local API token from config.
- **Streamable HTTP (cloud mode):** mounted on the FastAPI app at `/mcp` and protected by a bearer API token. This is the current MCP HTTP transport (the older HTTP+SSE transport is deprecated).

**Project resolution:** tools take an optional `project` argument (slug). If it is omitted, the server uses the project whose `repo_path` contains the host's working directory, or the `CONTEXTBRIDGE_PROJECT` env var.

**Tools**

| Tool | Kind | Purpose |
|---|---|---|
| `list_projects` | read | Discover projects |
| `get_project_context` | read | Compact prioritized context (`budget_tokens` param, default 4000) |
| `get_current_task` | read | Active task(s) + next actions + related files |
| `get_project_state` | read | Current state + open bugs + git summary + quality score |
| `get_decisions` | read | Active decisions (filter by key) |
| `get_failed_attempts` | read | Failures, `do_not_repeat` first |
| `get_recent_changes` | read | "What changed since version N / timestamp" |
| `get_context_diff` | read | Semantic diff between two versions |
| `create_handoff` | write | Generate handoff for a target agent |
| `update_context` | write | Structured patch (add task, complete task, add decision, add failure, add bug…) → new version |
| `save_context` | write | Agent submits an end-of-session summary → goes through the **extraction + conflict pipeline**, not a raw write |
| `start_session` / `end_session` | write | Timeline tracking for the calling agent |

**Resources:** `contextbridge://projects/{slug}/context`, `…/handoff/latest`, `…/decisions`, `…/failures`, `…/versions/{n}`.
**Prompts:** `resume_project` (renders the resume prompt for the current project) and `end_of_session_save` (instructs the agent to call `save_context`).

**MCP safety rules**
- Tool annotations mark read-only vs. destructive tools, so hosts can require user approval for writes.
- Write tools **never delete**. They archive, and they always create a version attributed to `source=mcp` and the agent name.
- Agent-submitted text passes through the same injection scanner as imports.
- Tool outputs wrap stored content in clearly delimited data blocks, so a poisoned decision cannot pose as instructions.

**Compatibility (documented honestly in MCP.md and verified during Phase 10):**

| Client | Expected support |
|---|---|
| Claude Code | Full (stdio + HTTP), tools/resources/prompts |
| Claude Desktop | Full via stdio config |
| Cursor | Tools via stdio / HTTP config; resource/prompt support may be partial |
| VS Code (Copilot agent mode) | MCP tools supported; check current docs |
| ChatGPT / Codex, Gemini CLI | MCP support exists in some products and modes, but varies; otherwise use the **handoff prompt** or `.contextbridge.json` fallback |
| Any other agent | Copy-paste handoff (always works) |

---

## 11. CLI Architecture

Built with Typer and Rich. It installs as `contextbridge` with the alias `cb`. The CLI talks to the API over REST (local server auto-detected at `http://127.0.0.1:8787`). A **`--local` direct mode** calls the core library straight against SQLite, so the CLI still works when no server is running.

Repo linkage: `cb init` writes `.contextbridge/project.toml` (project id + server URL, **no secrets**) into the repo and adds `.contextbridge/*.local*` to `.gitignore`. Credentials live in `~/.contextbridge/config.toml` (chmod 600).

| Command | What it does |
|---|---|
| `cb init` | Create or link a project for the current repo (interactive prompts for name, goal, stack) |
| `cb login` / `cb logout` | Store or clear the API token |
| `cb status` | Project, active task, version, quality score, git branch, dirty files, mismatch warnings |
| `cb save [FILE] [--agent claude] [--stdin]` | Import a conversation (file, stdin, or clipboard), with a live progress bar; prompts to resolve conflicts |
| `cb context [--section decisions] [--json]` | Print current context |
| `cb edit` | Open context as YAML in `$EDITOR`; saving creates a new version |
| `cb diff [FROM] [TO]` | Semantic diff (default: previous → current) |
| `cb log` | Version history (like `git log`) |
| `cb decisions [add]`, `cb failures [add]`, `cb tasks [add\|done\|start]`, `cb bugs` | Quick entity commands |
| `cb git` | Git snapshot + mismatch report |
| `cb handoff --target claude\|chatgpt\|gemini\|cursor\|generic [--budget 6000] [--copy] [--out FILE]` | Validate, then generate; `--copy` puts it on the clipboard (`pbcopy` on macOS) |
| `cb resume --target …` | Prints the resume prompt only |
| `cb changes` | "What changed while I was gone" |
| `cb export / cb import FILE` | `.contextbridge.json` portability |
| `cb mcp install --client claude-code\|claude-desktop\|cursor` | Prints or writes the MCP config snippet (asks before writing) |
| `cb server` | Start the local API + dashboard |

Exit codes: `0` ok, `1` user error, `2` validation warnings (e.g. `cb handoff` with Git mismatches unless `--force`), `3` server unreachable. That makes the CLI scriptable in hooks.

---

## 12. Frontend Page Structure

Style: Linear/Vercel-like. Neutral zinc palette, one accent (indigo), Inter + JetBrains Mono, 1px borders, dense but calm. Dark mode is the default, with a light-mode toggle. No gradients beyond the landing hero.

```
/                      Landing page (public)
/login, /register      Auth (cloud mode). Local mode auto-signs in
/app                   Dashboard
/app/projects          Projects list + "New project" dialog
/app/projects/:slug    Project workspace (tabs)
   ├─ overview         Status card, current task, quality ring, token savings, git card, "What changed", timeline
   ├─ context          Structured sections, inline edit, conflict banner → saves create a version
   ├─ tasks            Board: pending / active / done / blocked
   ├─ decisions        Table: decision, reason, alternatives, status, source agent
   ├─ failures         Cards with "do not repeat" badge
   ├─ files            Important files + git status per file
   ├─ git              Branch, commits, staged/unstaged/untracked, mismatch warnings, Sync button
   ├─ versions         Version list + side-by-side semantic diff viewer
   ├─ handoffs         History + "Create handoff" wizard
   ├─ import           Paste/upload conversation → live pipeline progress → review merge + conflicts
   └─ activity         Audit log + multi-agent timeline
/app/handoffs/:id      Handoff detail: source→target, token stats, quality, [Copy] [JSON] [Markdown] [Send to MCP]
/app/mcp               MCP setup instructions, per-client config snippets, connection test
/app/settings          Profile, API tokens, LLM provider + model, mode (local/cloud), data retention
```

**Global UI:** a sidebar (Dashboard, Projects, Context, Tasks, Decisions, Failures, Handoffs, Git, MCP, Settings) that scopes to the selected project. A ⌘K command palette (jump to project, "Create handoff", "Import conversation", "Sync git"). Keyboard shortcuts (`g d` dashboard, `g p` projects, `c h` create handoff, `?` shortcut sheet). Toasts via sonner. Skeleton loaders, polished empty states with a single CTA, and error states that show the API's human message.

**Frontend structure:** `src/pages`, `src/components/{ui,context,diff,git,handoff,layout}`, `src/api` (typed client generated from OpenAPI), `src/hooks` (TanStack Query + `useProjectSocket`), `src/lib`.

**Handoff wizard steps:**
1. Pick a target agent.
2. Validation checklist (✓ / ⚠) with [Fix Context] or [Create Anyway].
3. Budget slider.
4. Preview with a token and compression readout.

---

## 13. Security Model

**Threat model (what we defend against):**
1. Other users reading or writing your project (cloud mode).
2. Stolen or leaked credentials.
3. **Prompt injection** hidden in imported conversations or agent-submitted context.
4. Command injection via repo paths or git args.
5. Secret leakage (API keys pasted into chats and ending up in handoffs or logs).
6. Abuse of expensive LLM endpoints.

| Control | Implementation |
|---|---|
| Authentication | Cloud: JWT access (15 min) + rotating refresh token (7 days, httpOnly cookie). Passwords hashed with argon2. Local: hashed personal API tokens |
| Authorization | Every project route goes through a `require_project_role(role)` dependency using `project_members`. Unauthorized project access returns **404**, not 403, so project existence isn't leaked |
| Input validation | Pydantic models with max lengths; import size cap (default 2 MB / ~500k tokens); strict enums |
| Rate limiting | slowapi: auth 5/min/IP, imports and handoff generation 10/min/user |
| Secrets | Only via env vars / `.env` (gitignored). `.env.example` has no values. LLM keys stay server-side and never reach the browser. Settings loaded with pydantic-settings |
| Encryption | User-supplied LLM API keys (if stored) are encrypted at rest with Fernet using `ENCRYPTION_KEY`. TLS in cloud deploy. Local mode: DB file is chmod 600 |
| **Secret scrubbing** | Before storage and before any LLM call, imported text passes through a redactor (patterns for AWS/GitHub/OpenAI/Anthropic keys, JWTs, private key blocks, `password=`, and so on) → `[REDACTED:github_token]`. Env var *names* are kept, values dropped |
| **Prompt-injection defense** | (a) Conversation text is wrapped in delimited `<untrusted_conversation>` blocks, and the system prompt states it is data to analyze. (b) The LLM can only return a schema-validated JSON object and has **no tools**, so injected text has nothing to trigger. (c) A heuristic scanner flags phrases like "ignore previous instructions", "reveal API keys", and role-play overrides; flagged items are shown to the user and tagged. (d) Extracted items that look like instructions to ContextBridge are dropped or quarantined. (e) Handoff output puts stored content in fenced data sections under a fixed trusted header |
| Safe Git | `subprocess.run([...], shell=False)` with an **allowlist** of subcommands (`rev-parse`, `status --porcelain=v2`, `log`, `diff --stat`, `branch`). `repo_path` resolved with `Path.resolve()` and must contain `.git`. User values go after `--`. 10s timeout. `GIT_TERMINAL_PROMPT=0`. Hooks and external diff tools disabled via `-c core.hooksPath=/dev/null -c diff.external=`. **Read-only: we never commit, checkout, or push** |
| Data minimization | Raw conversations are not stored by default. LLM prompts and responses are not logged. File contents are never stored |
| Logging | Structured logs with a redaction filter. Correlation IDs. Errors are logged server-side with detail; clients get a friendly message and code |
| Audit | `audit_logs` for auth events, exports, handoffs, deletions, token creation |
| Headers/CORS | Strict CORS allowlist (`WEB_ORIGIN`), security headers middleware |
| Dependencies | Pinned versions, `pip-audit` + `npm audit` in CI |

---

## 13b. Core Algorithms (how the "smart" parts work)

### Merging (`ContextEngine.merge(current, incoming) → MergeResult`)
1. **Match** incoming items to existing ones. Tasks and bugs match by normalized title similarity (token-set ratio ≥ 0.85 via `rapidfuzz`), decisions by `key`, and files by `path`.
2. **Tasks:** status only moves forward (`pending → active → done`) unless the incoming data says explicitly `reopened`. A matched task takes the newer status. Unmatched incoming tasks are appended. Existing tasks missing from the session are **left alone**, because a session not mentioning a task doesn't mean it is gone. *(A✓ B✓ C-active + session "C✓, D active" → A✓ B✓ C✓ D-active.)*
3. **Decisions:** same key and same value → merge the reasons. Same key and a **different value** → create a `conflict` and keep the existing decision active. The only exception is when the incoming text explicitly signals a change ("switch from X to Y because…"); then the old decision becomes `superseded`, the new one becomes active, and the change is shown in the diff.
4. **Failures, requirements, constraints:** dedupe by similarity and append.
5. **Goal / architecture summary:** if they differ meaningfully, create a conflict. Goals are never silently replaced.
6. The output is a proposed snapshot plus a list of conflicts. `commit()` writes version N+1.

### Semantic diff (`diff(vA, vB)`)
Items are compared **by `id`** within each section → `added / removed / modified (field-level changes) / unchanged`. Scalars (goal, summary) are compared directly. The result also carries a human summary: `{"decisions": "+2", "tasks": "3 completed, 1 active", "architecture": "MODIFIED", "goal": "UNCHANGED"}`. The UI renders it as a GitHub-style +/- view per section.

### Quality score (0–100, fully explainable)

| Dimension | Weight | Scoring rule |
|---|---|---|
| Goal clarity | 15 | Goal exists (60) + ≥ 8 words (20) + description/stack present (20) |
| Current-state completeness | 15 | ≥ 1 state item (50) + architecture summary (30) + environment (20) |
| Task completeness | 15 | Has an active task (50) + no stale active tasks > 14 days (25) + tasks reference files (25) |
| Next-action clarity | 15 | ≥ 1 next action (60) + action is specific, ≥ 6 words and tied to a task (40) |
| Decision completeness | 15 | % of decisions with a reason (70) + % with alternatives (30); 0 decisions → 40 |
| Failure memory | 10 | ≥ 1 failure (50) + % with reason and recommendation (50); a young project with no failures gets a neutral 70 |
| Git consistency | 15 | 100 − 15 per mismatch (floor 0); no repo linked → excluded and weights renormalized |
| Penalty | — | −5 per unresolved conflict (max −20) |

Each dimension shows its reason list in the UI ("Decisions 90%: 1 of 10 decisions has no reason").

### Git mismatch rules
- A task marked `done` whose `related_files` have uncommitted changes → ⚠ "Saved context says *X* is complete, but the repository has uncommitted changes in these files."
- Modified or untracked files not referenced anywhere in context → ⚠ "N modified files are not reflected in context."
- The branch changed since the last snapshot → ℹ.
- Commits since the last context version that touch important files → ℹ "Context may be stale."
- Commit message keywords (`fix #…`, `revert`) matched to tasks and bugs → suggested updates.

(Running tests is out of scope for the MVP. We only surface the git state; a future plugin can add test results.)

### Compression & token accounting
1. Build candidate items with priority, a recency weight, and a token cost.
2. Always include CRITICAL items plus a fixed header.
3. Fill the remaining budget greedily by `priority_weight × recency / cost`.
4. For low-priority groups that don't fit, add one-line rollups ("+14 older completed tasks omitted").

Reported numbers: `source_tokens` (the raw imported conversations for that project, as estimated at import), `output_tokens`, `reduction % = 1 − out/source`. All are labeled **"≈ estimated (cl100k tokenizer)"**. In the README we will report only numbers measured on the demo data.

### Handoff / resume prompt rendering
There is one intermediate `HandoffPackage`, with a renderer per target:
- **Claude:** XML-tagged sections (`<project>`, `<decisions>`, `<failed_approaches>`…). Claude follows XML structure well.
- **ChatGPT/Codex:** Markdown headings with a short, directive preamble.
- **Gemini:** Markdown with an explicit "task first" ordering.
- **Cursor:** Markdown tuned for pasting into `.cursor/rules` or chat, with a file-path-heavy layout.
- **Generic:** plain Markdown plus the attached `.contextbridge.json`.

All of them share the fixed trusted instruction block: *continue, don't restart · verify repo state first · do not repeat rejected approaches · ask only if critical info is missing.*

---

## 14. Development Phases

Each phase ends with something runnable and tested.

| # | Phase | Deliverable | Est. effort |
|---|---|---|---|
| 1 | Architecture + requirements | This doc, finalized; ADRs for key choices | 0.5 day |
| 2 | Repo initialization | Monorepo skeleton, Python venv, `pyproject.toml`, Vite app, Docker Compose (Postgres), pre-commit, `.env.example`, CI stub | 0.5 day |
| 3 | Backend foundation | FastAPI app factory, settings, logging, error envelope, `/health`, test harness | 1 day |
| 4 | Database + models | SQLAlchemy models, Alembic migration, repositories, SQLite/Postgres switch | 1–2 days |
| 5 | Context engine | Pydantic `ProjectContext`, CRUD services, `commit()`, merge, conflict detection, priority rules | 2 days |
| 6 | AI extraction | LLM provider layer (Anthropic, OpenAI, Heuristic), preprocessing, redaction, injection scan, chunking, schema validation, import jobs + WS progress | 2–3 days |
| 7 | Versioning + diff | Version history, semantic diff, restore, "changes since", quality scorer | 1–2 days |
| 8 | Git integration | Safe git wrapper, snapshots, mismatch detection | 1 day |
| 9 | Handoff engine | Validation, token estimator, budget packer, target renderers, JSON/MD export, `.contextbridge.json` import/export | 2 days |
| 10 | MCP server | FastMCP tools/resources/prompts, stdio + HTTP, tests with the MCP client, compatibility doc | 1–2 days |
| 11 | CLI | Typer commands, config, clipboard, `mcp install` | 1–2 days |
| 12 | Frontend | Layout, command palette, all pages, diff viewer, handoff wizard, import flow, WS | 5–7 days |
| 13 | Auth/security hardening | JWT/refresh, API tokens, roles, rate limits, headers, audit, security tests | 2 days |
| 14 | Testing | Coverage pass: backend unit and integration, frontend component tests, injection and malformed-input suites | 2 days |
| 15 | Demo data | SentinelPay seed: 5 sessions (Claude ×3, ChatGPT, Git mismatch), `cb demo` command | 1 day |
| 16 | Deployment | Dockerfile, Render/Fly config, Vercel config, Neon Postgres, prod settings | 1 day |
| 17 | Documentation | README, ARCHITECTURE, API, MCP, SECURITY, CONTRIBUTING, screenshots, resume bullets | 1 day |

Note: basic auth plumbing (a current-user dependency, project membership checks) goes in during **Phase 3–4**, so no endpoint is ever built unauthenticated. Phase 13 hardens it rather than adding it late.

---

## 15. MVP Scope

**In the MVP (meets all 12 success criteria in the spec):**
- Projects (create, link repo), local mode (SQLite, API token) + Postgres via Docker
- Paste/upload conversation → extraction (Anthropic or OpenAI, with a heuristic fallback) → structured context
- Manual edits → versions → semantic diff (v1 → v2)
- Merge + conflict detection with resolution UI
- Git snapshot + mismatch warnings
- Handoff validation, prioritized compression, target renderers (Claude, ChatGPT, Gemini, Cursor, Generic), copy/JSON/Markdown
- MCP server (stdio) with the core tools
- CLI: `init, status, save, context, diff, log, git, handoff, resume, changes, export/import, mcp install`
- Dashboard, project workspace tabs, handoff page, ⌘K, dark/light
- Quality score, token estimates, "What changed", multi-agent timeline
- SentinelPay demo seed
- Tests + docs + deploy configs

**Deliberately cut from the MVP:** team invitations UI (the schema supports members, but there is no invite flow), OAuth login, the MCP HTTP transport in production (built, but documented as beta), test-runner integration, landing page animations.

---

## 16. Future Scope (roadmap, not built)

Browser extension for automatic conversation capture · VS Code / Cursor extension · automatic session capture via agent hooks (e.g. Claude Code hooks calling `cb save`) · Slack/Discord import · team workspaces, org accounts, invitations, RBAC UI · end-to-end encrypted cloud sync · local LLM provider (Ollama) · semantic search over context (embeddings / pgvector) · project knowledge graph · agent performance analytics · context quality benchmarking · automatic task generation · multi-agent orchestration / AI-to-AI delegation · LLM-assisted conflict resolution · context marketplace/templates · test-runner and CI status in Git verification.

---

## 17. Risks and Technical Challenges

| Risk | Why it's hard | Mitigation |
|---|---|---|
| Extraction quality | LLMs miss or invent facts, and chunk boundaries split context | Strict JSON schema, per-chunk extraction + reduce step, source quotes kept for review, user review screen before commit, golden-conversation tests |
| Conflict false positives/negatives | "Postgres" vs "PostgreSQL 16" isn't a conflict | Normalize values, similarity thresholds, decision `key`s, and the user as final arbiter |
| Prompt injection | Imports are adversarial by nature | Tool-less extraction, schema-only output, delimiting, scanner, quarantine, tests with malicious corpora |
| Token count accuracy | Every vendor tokenizes differently | Always label estimates, use one consistent tokenizer, never claim exact numbers |
| Cost of LLM calls on long chats | 150k tokens = real money | Noise removal before the LLM, chunk-level caching by hash, a cheap default model, budget warnings, heuristic mode |
| SQLite ↔ Postgres drift | JSON and constraint differences | Portable SQLAlchemy types, run the test suite on both in CI |
| MCP ecosystem churn | The spec and client support evolve | Use the official SDK, isolate MCP in its own package, keep a compatibility table with "last verified" dates |
| Git edge cases | Detached HEAD, no commits, submodules, huge repos | Defensive parsing (`--porcelain=v2`), caps on output size, clear error messages |
| Scope creep | The spec is large | Phases gated by the MVP checklist; everything else goes to the roadmap |
| Stale context | Context drifts from reality | Git verification, "last verified" timestamps, stale-task detection in the quality score |

---

## 18. Recommended Repository Structure

This improves on the spec's layout. The Python core is **one installable package** shared by the API, MCP server, and CLI, so logic can't be duplicated.

```
contextbridge/
├── apps/
│   ├── api/                         # FastAPI HTTP layer only (routers, deps, WS)
│   │   ├── contextbridge_api/
│   │   │   ├── main.py
│   │   │   ├── routers/             # projects, context, versions, git, handoffs, imports, auth…
│   │   │   ├── deps.py              # auth + project-role dependencies
│   │   │   ├── ws.py
│   │   │   └── errors.py
│   │   ├── alembic/ + alembic.ini
│   │   └── pyproject.toml
│   └── web/                         # React + Vite + TS + Tailwind + shadcn/ui
│       ├── src/{pages,components,api,hooks,lib}
│       └── package.json
├── packages/
│   ├── core/                        # contextbridge_core: the brain
│   │   └── contextbridge_core/
│   │       ├── schema/              # Pydantic ProjectContext, package format (source of truth)
│   │       ├── db/                  # models, session, repositories
│   │       ├── context/             # engine, merge, conflicts, priority
│   │       ├── extraction/          # preprocess, redact, injection, chunk, pipeline
│   │       ├── llm/                 # base.py, anthropic.py, openai.py, heuristic.py
│   │       ├── versioning/          # diff, history, changes_since
│   │       ├── gitint/              # safe_git.py, snapshot.py, mismatch.py
│   │       ├── handoff/             # validate, compress, tokens, renderers/
│   │       ├── quality/             # scorer
│   │       ├── security/            # passwords, tokens, jwt, crypto, audit
│   │       └── services/            # use-case layer called by API/MCP/CLI
│   └── context-schema/              # exported JSON Schema + generated TS types
├── mcp-server/                      # contextbridge_mcp (FastMCP), thin wrapper over core
├── cli/                             # contextbridge_cli (Typer), thin wrapper over API/core
├── tests/
│   ├── core/  api/  mcp/  cli/  security/  fixtures/conversations/
├── demo/                            # SentinelPay seed conversations + seed script
├── docker/                          # api.Dockerfile, web.Dockerfile
├── docs/                            # PLAN.md, ARCHITECTURE.md, API.md, MCP.md, SECURITY.md, adr/
├── .github/workflows/ci.yml
├── docker-compose.yml               # postgres + api (+ web optional)
├── Makefile                         # make dev / test / seed / lint
├── .env.example
├── .gitignore
├── CONTRIBUTING.md
└── README.md
```

---

## Open Questions for You (answer before or at START)

1. **LLM provider for development:** do you have an Anthropic or OpenAI API key? (Everything also works in heuristic mode with none.)
2. **Local DB:** is Docker Desktop installed (for Postgres)? If not, we start on SQLite and add Postgres later.
3. **Versions:** confirm Python ≥ 3.11 and Node ≥ 20 (`python3 --version`, `node --version`).
4. **Location:** is `~/Desktop/ContextBridge` the repo location, and should it be a new GitHub repo?
