# ADR-015: Phase 4 database reconciliations

- **Status:** Accepted, 2026-09-13
- **Plan refs:** §4.6, §6, §23; recorded as AM14–AM19 in [PLAN §26](../PLAN.md)
- **Verification:** `tests/db/` (run on SQLite and PostgreSQL 16 in CI); closes A15 in
  [assumptions.md](../research/assumptions.md)

## Context

Phase 4 turned §6 into real tables and ran every constraint on both SQLite and PostgreSQL. That
found places where §6 disagreed with the §7 schema or with itself. Changing §6 after the lock needs
an ADR, so the fixes are recorded here.

## Decision

1. **Wider columns.** A test now checks that every allowed enum value fits its column.
   - `source_kind` VARCHAR(12) → VARCHAR(20) on item tables and `context_versions`:
     `conflict_resolution` is 19 characters.
   - `token_method` VARCHAR(16) → VARCHAR(24): `anthropic_count_tokens` (AM12) is 22 characters.
   - Git SHAs (`git_snapshots.head_sha`, `context_versions.git_head_at_commit`) VARCHAR(40) →
     VARCHAR(64): SHA-256 repositories have 64-character ids, and the schema's `GitSha` allows them.
   - `audit_logs.request_id` VARCHAR(32) → VARCHAR(40), matching `RequestContext.request_id`.
2. **Items accept `source_kind = conflict_resolution`**, like the schema's `Provenance`. Otherwise a
   valid snapshot item could not be stored in the head tables (invariant I1).
3. **Extra CHECK constraints that mirror schema rules:** a task has `blocked_reason` exactly when it
   is blocked; `archived_at` and `archived_in_version` are set together; emails are lowercase;
   `parent_number` is NULL only for v1 and is smaller than `number`; `raw_text` is stored only when
   `raw_retained`; a conflict has `resolved_at` exactly when it is resolved; counters are
   non-negative.
4. **A third deferred foreign key.** `context_versions.proposal_id` and
   `proposals.applied_version_id` form a cycle, so `applied_version_id` is `use_alter`, like
   `projects.published_handoff_id` and `context_heads.head_version_id`. On PostgreSQL the migration
   adds these three keys after all tables exist. SQLite cannot add constraints later, so they are
   written inside `CREATE TABLE`, which SQLite allows for tables created later.
5. **Composite keys are NO ACTION, not SET NULL.** SET NULL on `(project_id, session_id)` would also
   null `project_id`, which is NOT NULL. PostgreSQL can null a single column; SQLite cannot. So a
   session that items, versions or imports refer to cannot be deleted. Phase 5 must clear those
   references first or refuse the deletion. Deleting a project still cascades to everything it
   owns, and a test on both databases checks this.
6. **`conflicts.entity_type` has no CHECK constraint yet.** Phase 11 defines its values and adds the
   constraint in a migration.
7. **Migrations live in the core** (`contextbridge_core/infra/db/migrations`, with `alembic.ini` at
   the repository root) instead of `apps/api/alembic` (§23). The CLI and the MCP server open the
   same local database, and adapters must not depend on each other. `alembic.ini` stores no URL:
   it reads `CB_DATABASE_URL`, or uses the local SQLite file.
8. **Start-up.** Local mode upgrades its SQLite database automatically. Cloud mode refuses to start
   on an outdated schema (`DATABASE_NOT_READY`, HTTP 503) until an operator runs
   `python -m contextbridge_api.manage migrate`. Migrating a shared production database is a
   deliberate step.
9. **Connections and time.**
   - SQLite: SQLAlchemy emits `BEGIN` itself (the sqlite3 module's implicit transactions are
     turned off), so DDL is transactional and SAVEPOINTs work. Every connection sets
     `foreign_keys=ON`, `busy_timeout=5000`, `journal_mode=WAL` and `synchronous=NORMAL`. The file
     is created with mode 0600.
   - Timestamps go through one `UTCDateTime` column type. It refuses naive datetimes, stores UTC
     (naive UTC on SQLite, TIMESTAMPTZ on PostgreSQL), and always returns aware UTC values.

## Consequences

- The database enforces the rules the plan relies on (I2, I5, the single owner, scoped MCP tokens,
  task status timestamps) even if application code has a bug. The same tests pass on SQLite and
  PostgreSQL.
- A migration-versus-models drift test (`compare_metadata`) fails if a model changes without a
  migration.
- Session deletion (Phase 5) has one more rule to honour (item 5).
