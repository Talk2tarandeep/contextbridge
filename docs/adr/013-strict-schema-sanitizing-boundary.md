# ADR-013: Strict schema models; sanitizing happens at the ingestion boundary

- **Status:** Accepted, 2026-09-11 (new in Phase 1; refines §7.8)
- **Plan refs:** §7.8, §9.1, §18.7

## Context

§7.8 said text hygiene should both "remove and flag" hidden characters. Phase 1 needs one clear rule for *where* that happens. The same Pydantic models validate API input, stored snapshots, and portable packages. A model that silently rewrites text would hide tampering, for example a package containing bidirectional-override characters.

## Decision

There are two kinds of text type.

1. **Strict `Text*` types**, used in stored content, API DTOs, and packages:
   - Normalize to Unicode NFC and trim surrounding whitespace.
   - **Reject** NUL, control characters (except `\n` and `\t`), bidirectional overrides (U+202A–202E, U+2066–2069), and zero-width characters (U+200B–200D, U+2060, U+FEFF).
   - Reject text that is too long.
2. **Lenient `CandText*` types**, used only in `ExtractionResult` (LLM or heuristic output):
   - Strip the forbidden characters.
   - Truncate over-long text to the limit, ending with `…`.
   - The ingestion boundary calls `sanitize_text()`, which returns the cleaned text plus findings. Those findings feed the injection scanner and quarantine.

Paths and environment-variable names inside candidates are kept as raw strings. The merge step validates them and SKIPs invalid ones (`INVALID_PATH`).

## Consequences

- A tampered package fails validation instead of being silently cleaned.
- LLM output that is merely messy still validates and is visible in review.
