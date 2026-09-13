# Existing Solutions: Verified Landscape

| | |
|---|---|
| Checked | 2026-09-11 (Phase 1) |
| Method | Primary sources only: official docs, help centres, official repos. Search-engine summaries are used only to *locate* a source; where a claim rests only on a secondary source, it is marked ⚠️ |
| Rule | Only ✅ or ✏️ claims may appear in the README or other final docs. ❌ claims are removed. ⚠️ claims must be re-checked before they are used |

Verdicts: ✅ confirmed · ✏️ corrected (the v2 plan's wording was wrong or incomplete) · ❌ removed · ⚠️ secondary source only

---

## C1: Vendor memory features

| Claim | Verdict | Finding | Source |
|---|---|---|---|
| ChatGPT has memory | ✅ | Two mechanisms: **saved memories** (explicitly remembered) and **chat history** (insights from past chats). Saved memories are stored separately from chats. Users can delete them or turn memory off. ChatGPT also has **Projects** | [OpenAI Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq) · [Projects in ChatGPT](https://help.openai.com/en/articles/10169521-projects-in-chatgpt) |
| Claude has Projects and memory | ✅ ✏️ | Files in a project's **knowledge base** are used across all chats in that project. **Memory** synthesizes chat history. **Each project has its own separate memory space and project summary** (v2 did not mention project-scoped memory) | [Claude Help: chat search and memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context) · [What are projects?](https://support.claude.com/en/articles/9517075-what-are-projects) |
| Gemini has Gems and memory | ✅ ✏️ | Gemini offers personalization from past chats, "Instructions"/"Saved info", and Gems. **Correction:** Gemini also offers **importing chat history and memories from other AI platforms**, so some cross-vendor *personal-memory* import already exists | [Gemini Help: memory of past chats](https://support.google.com/gemini/answer/16598469) · [Import memory to Gemini](https://gemini.google/import-memory/) |

**Gap (revised wording).** These features store *personal* or *per-project conversational* memory inside one vendor, and one vendor (Gemini) can import from others. None that we found stores project knowledge as typed, versioned records (task, decision with reason, failed approach) that are checked against a Git repository and exportable to *any* agent.

## C2: Repository instruction files

| Claim | Verdict | Finding | Source |
|---|---|---|---|
| `CLAUDE.md` is loaded by Claude Code | ✅ ✏️ | Loaded at launch from the working directory and every parent directory. Also `.claude/CLAUDE.md`, `CLAUDE.local.md`, `.claude/rules/`, and `@imports`. There is also **auto memory** (`~/.claude/projects/<project>/memory/`). **Correction:** "Claude Code reads `CLAUDE.md`, not `AGENTS.md`." The docs recommend a `CLAUDE.md` that imports `@AGENTS.md`. `/import` can bring another agent's config into Claude Code | [Claude Code: memory](https://code.claude.com/docs/en/memory) |
| `AGENTS.md` is a cross-agent format | ✅ | "A simple, open format for guiding coding agents", stewarded by the Agentic AI Foundation under the Linux Foundation. Listed supporters include Codex, Cursor, Gemini CLI, GitHub Copilot's coding agent, VS Code, Jules, Zed, Warp, Devin, Windsurf, Aider and others | [agents.md](https://agents.md/) |
| Cursor uses `.cursor/rules` | ✅ ✏️ | Project rules live in `.cursor/rules` as **`.mdc`** files with frontmatter. Cursor also supports `AGENTS.md`, User Rules and Team Rules | [Cursor docs: Rules](https://cursor.com/docs/rules) |
| GitHub Copilot uses `.github/copilot-instructions.md` | ✅ ✏️ | Also path-specific `.github/instructions/*.instructions.md`, plus `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` for agents | [GitHub Docs: repository instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions) |
| Gemini CLI uses `GEMINI.md` | ✅ | Hierarchical: `~/.gemini/GEMINI.md` plus the working directory and its parents up to the `.git` root. Supports `/memory show|refresh|add` and `@file.md` imports | [Gemini CLI: GEMINI.md](https://geminicli.com/docs/cli/gemini-md/) |

**Gap (confirmed).** These are hand-written instruction files. They carry no task state, no record of failed approaches with reasons, no versioned semantic diff, and no Git-consistency check. Claude Code's auto memory is automatic but tied to Claude Code on one machine, and it deliberately skips anything derivable from the code.

**Design implication.** Instruction files are *complementary*. A future opt-in "write handoff into `AGENTS.md` / `CLAUDE.md`" feature is technically viable, but the files differ by agent, as the table above shows. That feature stays on the roadmap.

## C3: Handoff and summary prompts

| Claim | Verdict | Finding | Source |
|---|---|---|---|
| Agents can compact or summarize long sessions | ✅ | Claude Code has `/compact`. After compaction it re-reads the project-root `CLAUDE.md` | [Claude Code: memory](https://code.claude.com/docs/en/memory) |
| People ask an AI to "summarize this chat for another AI" | ⚠️ | Common practice. It is a user behaviour, not a product, so we describe it only in general terms | — |

**Gap (confirmed).** A summary is one unstructured text blob. It cannot be merged, versioned, or queried, and a compaction summary stays inside the same tool.

## C4: Memory layers and MCP memory servers

| Claim | Verdict | Finding | Source |
|---|---|---|---|
| Mem0 is a memory layer for agents | ✅ | "The Memory Layer for AI Agents". A managed or self-hosted memory layer with an optional graph layer | [mem0 GitHub](https://github.com/mem0ai/mem0) · [Mem0 docs](https://docs.mem0.ai/platform/overview) |
| Zep is agent memory | ✅ ✏️ | Built on **Graphiti, a temporal knowledge graph**. **Correction:** facts carry validity intervals (when they became and stopped being true) and ingestion time. So "provenance" and "history of facts" are **not unique** to ContextBridge | [Zep paper (arXiv 2501.13956)](https://arxiv.org/abs/2501.13956) · [Zep docs](https://help.getzep.com/graph-overview) |
| The MCP reference servers include a memory server | ✅ | Reference "Memory" server: "Knowledge graph-based persistent memory system". It is one of 7 active reference servers | [modelcontextprotocol/servers](https://github.com/modelcontextprotocol/servers) |

**Gap (revised wording).** These are general-purpose memory infrastructure (facts, entities, time-aware graphs) that you build an agent on top of. As far as we found, none ships a *software-project* model: tasks with states, decisions keyed by topic with reasons, a do-not-repeat failure memory, Git verification, and cross-agent handoff rendering.

## C5: Chat exporters

| Claim | Verdict | Finding |
|---|---|---|
| Browser extensions export transcripts | ❌ removed as a specific claim | No specific product was verified. The docs will only say that users can copy or paste, or use a vendor's export feature where one exists. ContextBridge does not depend on any exporter |

## C6: Agent-native session resume

| Claim | Verdict | Finding | Source |
|---|---|---|---|
| Agents can resume their own sessions | ✅ | Claude Code: `--continue` (most recent session in the directory), `--resume <id>`, `/resume`. Codex CLI can also resume previous sessions | [Claude Code: sessions](https://code.claude.com/docs/en/sessions) · [Codex CLI reference](https://developers.openai.com/codex/cli/reference) |

**Gap (confirmed).** Resume works only inside the same tool.

---

## Revised differentiation statement (replaces PLAN §3 wording)

> Existing tools cover **vendor memory** (one vendor, personal or project conversational memory), **instruction files** (hand-written, static), **session resume** (same tool only), and **general memory infrastructure** (facts and time-aware graphs, including provenance, as in Zep).
>
> ContextBridge combines a **software-project knowledge model** with four things that, as far as we found, no single existing tool offers together:
> 1. **Typed, versioned project records** (tasks, decisions with reasons, do-not-repeat failures) with semantic diffs and conflict review.
> 2. **Verification against the real Git repository.**
> 3. **Cross-agent delivery** as a prompt, a portable file, or over MCP.
> 4. **Local-first** operation.

Claims we will **not** make:
- "Only tool with provenance or history of facts" (Zep has temporal provenance).
- "No cross-vendor memory import exists" (Gemini imports from other platforms).

## Sources used

- https://help.openai.com/en/articles/8590148-memory-faq
- https://help.openai.com/en/articles/10169521-projects-in-chatgpt
- https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context
- https://support.claude.com/en/articles/9517075-what-are-projects
- https://support.google.com/gemini/answer/16598469
- https://gemini.google/import-memory/
- https://code.claude.com/docs/en/memory
- https://code.claude.com/docs/en/sessions
- https://agents.md/
- https://cursor.com/docs/rules
- https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions
- https://geminicli.com/docs/cli/gemini-md/
- https://github.com/mem0ai/mem0
- https://arxiv.org/abs/2501.13956
- https://github.com/modelcontextprotocol/servers
- https://developers.openai.com/codex/cli/reference
