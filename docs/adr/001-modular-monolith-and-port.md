# ADR-001: Modular monolith with a single core port; thin adapters

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §4.1–4.4, §15.2, §16.1

## Context

ContextBridge has three entry points: the REST API used by the web UI, the MCP server, and the CLI. If business rules (merge classification, authorization, handoff validation) were written separately in each one, they would drift apart. That drift would be a source of bugs and of authorization gaps.

## Decision

- All business rules live in `contextbridge_core`, which has three layers: *domain* (pure functions), *application services*, and *infrastructure*.
- The core exposes one public interface, `ContextBridgePort`, a Python `Protocol`. Every method takes an `Actor` and returns Pydantic DTOs.
- There are two implementations. `LocalContextBridge` runs in-process and is the real implementation. `RemoteContextBridge` is an HTTP transport only and ships in Final Polish.
- The REST, MCP, and CLI adapters may import only `contextbridge_core.port`, `contextbridge_core.schema`, and `contextbridge_core.errors`.
- `import-linter` contracts enforce this rule in CI (added in Phase 2).

## Consequences

- Adapter code is roughly 10 lines per operation. A rule only ever changes in one place.
- A shared contract test suite runs against both port implementations.
- The system is deliberately not microservices. It can be split later along the service boundaries if that is ever needed.
