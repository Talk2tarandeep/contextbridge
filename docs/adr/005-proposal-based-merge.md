# ADR-005: Proposal-based merge with five change classes

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §9.2–9.9, §19 P6/P11

## Context

Extracted knowledge is noisy and may be adversarial. The product promises that knowledge is never silently overwritten.

## Decision

- Extraction never writes to the context directly. It produces a **proposal**.
- `merge()` is a pure, deterministic function. It classifies every candidate change into exactly one of five classes:

  | Class | Meaning |
  |---|---|
  | AUTO | Safe to apply automatically (new items, forward status changes) |
  | REVIEW | Needs a human to approve |
  | CONFLICT | Contradicts existing knowledge; becomes an unresolved conflict |
  | SKIP | Duplicate or stale; ignored |
  | QUARANTINE | Suspected injection or secret; never applied without explicit release |

- Absence never means deletion: if a conversation doesn't mention an item, the item stays.
- `ExtractionResult` has no delete operation.
- What each class does in each channel (web, CLI, MCP) is a policy defined in `ImportService`.
- **MVP-1 simplification:** new items are AUTO, and anything touching an existing item is REVIEW. The full classification rules and the CONFLICT class arrive in Phase 11.

## Consequences

- The design needs a review UI and a proposals table.
- The validated `ExtractionResult` is stored with the proposal, so the merge can be re-run if the head moves (rebase) without keeping the raw conversation.
