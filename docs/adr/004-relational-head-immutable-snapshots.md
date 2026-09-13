# ADR-004: Relational head state plus immutable JSON snapshots

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §6.5, §6.9, §10.2

## Context

Two needs pull in different directions. Queries and edits need indexed, constrained rows ("all active decisions", "one active decision per key"). History and diffs need exact, immutable copies of any past version.

## Decision

- The current state lives in relational item tables plus `context_heads`.
- Each version stores an immutable `ContextSnapshot` JSON in `context_versions`.
- **Only `ContextService.commit()` writes context tables**, in one transaction with optimistic locking on `head_number`.
- **Invariant I1:** serializing the head rows gives the same content hash as the head snapshot. A property test checks this, and `cb doctor` can check it at any time.
- Commits whose content hash is unchanged are rejected with `NO_CHANGES`.

## Consequences

- Diffs between any two versions are pure JSON comparisons, with no event replay.
- The data is stored in two representations. The single-writer rule and the I1 tests are the safeguard against drift.
- The canonical form is defined in `contextbridge_core.schema.canonical`: lists sorted deterministically, sets deduplicated and sorted, sorted JSON keys, UTF-8.
