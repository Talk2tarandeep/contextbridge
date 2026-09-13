# ADR-011: Token numbers are labelled estimates, with an offline heuristic by default

- **Status:** Accepted, 2026-09-11
- **Plan refs:** §5, §12.6
- **Verification:** A9 in [assumptions.md](../research/assumptions.md)

## Context

Token counts depend on the target model's tokenizer. Phase 1 confirmed from `tiktoken` 0.14.0 source that `cl100k_base` is downloaded from `openaipublic.blob.core.windows.net` on first use and cached in `TIKTOKEN_CACHE_DIR` or the system temp directory. That download breaks the offline-first goal. Anthropic provides an exact counter (`messages.count_tokens`), but it needs the network and an API key.

## Decision

- `TokenEstimator` is an interface. Every number is a `TokenEstimate(value, method, is_estimate=True)`.
- **Default method:** `heuristic_v1`, which is offline and deterministic.
- **Optional methods:** `tiktoken_cl100k`, if the encoding is already cached, and `anthropic_count_tokens`, which is exact for Claude targets but online.
- Any comparison, such as a reduction percentage, must use the same method on both sides.
- The UI always shows "≈ estimated (method)".

## Consequences

- We never claim exact token counts.
- Resume and README metrics quote only measured values, with the method named.
