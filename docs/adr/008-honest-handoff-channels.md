# ADR-008: Handoff channels are prompt, file, and MCP pull; no claimed auto-transfer

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §12
- **Verification:** A7, A12, A13 in [assumptions.md](../research/assumptions.md)

## Context

The project must not pretend to inject context into Claude, ChatGPT, Gemini, or Cursor. Research confirmed two things. MCP servers only answer requests; in spec 2026-07-28, servers do not initiate requests. And MCP support in ChatGPT is limited to developer mode on Business, Enterprise, and Edu plans, and only for remote servers.

## Decision

- There are three delivery channels:
  1. **Copy prompt**, which works everywhere.
  2. **File**: `handoff.md` or `.contextbridge.json`.
  3. **MCP pull**, for hosts where the server has been configured.
- "Send to MCP" is renamed **"Publish for MCP"**. It marks a handoff as the one served by `contextbridge://project/handoff/latest`.
- Target renderers change only the layout, not the facts:
  - Claude gets XML-tagged sections, following Anthropic's guidance to "use XML tags to structure your prompts".
  - ChatGPT gets Markdown headings, which OpenAI's guides recommend, with XML also accepted.
  - Gemini gets consistent Markdown or XML delimiters, per Google's prompt design guide.
- We make no claim that any target performs better unless we have measured it.

## Consequences

- The copy-prompt fallback is always available and always tested.
- Writing into agent instruction files (`AGENTS.md`, `CLAUDE.md`, `.cursor/rules/*.mdc`, `GEMINI.md`) stays on the roadmap, because each agent reads different files (see the landscape C2 section).
