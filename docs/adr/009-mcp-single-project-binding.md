# ADR-009: MCP uses SDK v2, single-project binding, scoped tokens, and spec 2026-07-28

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §15 (as amended in §25)
- **Verification:** A1–A8 in [assumptions.md](../research/assumptions.md)

## Context

Phase 1 found three facts that differ from the v2 plan's assumptions:

- The official Python SDK is **v2.2.0**, released 2026-09-07. `FastMCP` was renamed `MCPServer` (`from mcp.server.mcpserver import MCPServer`).
- The current MCP spec, **2026-07-28**, is **stateless**. It has no sessions and no `initialize` handshake. State that must carry across calls should be passed as explicit handles in tool arguments. Logging goes to stderr, because the protocol-level Logging feature is deprecated.
- Remote (HTTP) authorization is based on **OAuth 2.1**. The server acts as a resource server, must publish Protected Resource Metadata, and must validate the token audience. For stdio, the spec says servers "SHOULD NOT follow this specification, and instead retrieve credentials from the environment."

## Decision

- Pin the SDK to `mcp>=2.2,<3`. Use `MCPServer`, return Pydantic models from tools (this gives an `outputSchema` plus `structuredContent`, confirmed by a spike), and raise `ToolError` for domain errors. `ToolError` produces `isError: true`, also confirmed by the spike. Never raise `MCPError` for domain errors, because the SDK turns that into a protocol-level JSON-RPC error.
- Each server process is bound to exactly one project at startup. Tools take **no project argument**.
- **stdio (MVP-2):** the credential is a project-scoped `read` or `propose` token, read from the local environment (`~/.contextbridge/credentials.toml`, mode 0600). This matches the spec's guidance for stdio.
- `start_session` returns a `session_id` handle that the agent passes on later calls. This is the stateless-spec pattern.
- Tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) are set as hints. The spec says clients **MUST** treat annotations as untrusted, so security never relies on them.
- **Streamable HTTP (Final Polish):** the server must validate the `Origin` header (403 if invalid) and bind to localhost when running locally. Remote MCP ships only with spec-conformant OAuth 2.1 resource-server authorization, using the SDK's `token_verifier` and `AuthSettings`. Until then, remote MCP is **not offered**, and the plan's "bearer API token" idea for remote MCP is withdrawn.

## Consequences

- Phase 13 targets SDK v2 APIs. A pinned major version protects against churn.
- Host support was verified from official docs where possible (A7). ChatGPT requires remote MCP and developer mode, so for most ChatGPT users the copy-prompt channel remains the default.
