# ADR-012: Security baseline from Phase 3, with security criteria in every phase

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §18, §19

## Context

Security that is added only at the end tends to leave gaps. The main threats are specific to this product: prompt injection, injected text being passed on to the next agent, command execution through Git, cross-project access, and secret leakage.

## Decision

- **Phase 1:** text hygiene and path validation in the schema.
- **Phase 2:** secret scanning.
- **Phase 3:** Actor-based authorization, middleware hardening, rate limits, and log redaction.
- **Every later phase:** adds its own security acceptance criteria (§19).
- **Phase 16:** hardens and audits the controls. It does not introduce them.
- The threat model in §18.2 is the checklist for Phase 16.

## Consequences

- Early phases take slightly longer.
- `tests/security/` grows with every phase.
