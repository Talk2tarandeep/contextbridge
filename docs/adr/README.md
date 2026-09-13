# Architecture Decision Records

An ADR records one significant decision: its context, the choice made, and the consequences. After the Phase 1 lock, changing §6 (DB), §7 (schema), §9 (merge), or §15 (MCP) of [PLAN.md](../PLAN.md) requires a **new ADR** that supersedes the old one. Accepted ADRs are never edited except to mark them superseded.

| # | Title | Status |
|---|---|---|
| [001](001-modular-monolith-and-port.md) | Modular monolith with a single core port; thin adapters | Accepted |
| [002](002-sqlite-local-postgres-cloud.md) | SQLite for local mode, PostgreSQL for cloud; portability rules | Accepted |
| [003](003-prefixed-ulid-ids.md) | Prefixed ULID identifiers | Accepted |
| [004](004-relational-head-immutable-snapshots.md) | Relational head state plus immutable JSON snapshots | Accepted |
| [005](005-proposal-based-merge.md) | Proposal-based merge with five change classes | Accepted |
| [006](006-decision-keys.md) | Hierarchical decision keys and one active decision per key | Accepted |
| [007](007-read-only-git-runner.md) | Read-only, allowlisted, config-neutralized Git runner | Accepted |
| [008](008-honest-handoff-channels.md) | Handoff channels: prompt, file, MCP pull; no claimed auto-transfer | Accepted |
| [009](009-mcp-single-project-binding.md) | MCP: SDK v2, single-project binding, scoped tokens, spec 2026-07-28 | Accepted |
| [010](010-authentication.md) | Authentication: local one-time link, cookie JWT, hashed API tokens | Accepted |
| [011](011-token-estimates.md) | Token numbers are labelled estimates; offline heuristic by default | Accepted |
| [012](012-security-baseline-every-phase.md) | Security baseline from Phase 3; security criteria in every phase | Accepted |
| [013](013-strict-schema-sanitizing-boundary.md) | Strict schema models; sanitizing happens at the ingestion boundary | Accepted |
| [014](014-llm-provider-defaults.md) | LLM provider defaults: no sampling params, schema-constrained output | Accepted |
| [015](015-phase4-database-reconciliations.md) | Phase 4 database reconciliations: column widths, extra checks, migrations in the core | Accepted |
