# ADR-006: Hierarchical decision keys and one active decision per key

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §6.5, §9.3, §9.10

## Context

Conflict detection needs to know when two decisions answer the *same question*. Free-text similarity is not reliable enough for that.

## Decision

- Every decision has a `key`, which is a hierarchical slug matching `^[a-z0-9]+(\.[a-z0-9_]+){0,2}$`, with a maximum length of 64.
- Keys come from a seeded vocabulary (for example `database.primary`, `realtime.transport`) or take the form `custom.<slug>`.
- The comparable value is stored in `value_norm`, normalized through an alias map. For example, `postgres`, `pg`, and `PostgreSQL 16` all normalize to `postgresql`.
- A database partial unique index enforces **at most one active decision per (project, key)**. The schema validator enforces the same rule.

## Consequences

- Unrelated stores need distinct keys, for example `database.primary` and `database.cache`.
- Key inference and the alias map are maintained code in `domain/merge/aliases.py`. Their accuracy is calibrated in Phase 11 (A18).
