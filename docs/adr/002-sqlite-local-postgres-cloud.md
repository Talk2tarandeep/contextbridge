# ADR-002: SQLite for local mode, PostgreSQL for cloud; portability rules

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §4.5, §4.6, §5, §6.1
- **Verification:** A15 in [assumptions.md](../research/assumptions.md)

## Context

Local-first operation needs zero-setup storage. Cloud mode needs concurrency and managed backups.

## Decision

- **Local mode:** SQLite at `~/.contextbridge/contextbridge.db`, file mode 0600, WAL mode, `busy_timeout=5000`.
- **Cloud mode and Docker development:** PostgreSQL 16.
- **Portability rules:**
  - Never query inside JSON columns in SQL.
  - Use `VARCHAR` with `CHECK` constraints instead of native enums.
  - Partial indexes use both `sqlite_where` and `postgresql_where`.
  - Cross-project isolation uses composite foreign keys.
  - CI runs the full test suite against both databases.

## Consequences

- Some Postgres-only features (JSONB operators, native enums) are not used.
- The Phase 1 spike confirmed on SQLite that a partial unique index (one active decision per key) and composite-FK isolation are both enforced. The Postgres check happens in Phase 4.
