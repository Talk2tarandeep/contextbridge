# ADR-014: LLM provider defaults with no sampling parameters and schema-constrained output

- **Status:** Accepted, 2026-09-11 (new in Phase 1; amends §9.1 and D1)
- **Plan refs:** §5, §9.1, §18.7
- **Verification:** A16 in [assumptions.md](../research/assumptions.md)

## Context

The plan said extraction runs at "temperature 0". Current Anthropic models (Opus 5, 4.7 and later, Sonnet 5, Fable) **reject** sampling parameters (`temperature`, `top_p`, `top_k`) with a 400 error. Structured output is supported natively through `output_config.format`, and the Python SDK's `client.messages.parse()` validates responses against a schema.

## Decision

- **`AnthropicProvider`:**
  - Python SDK package: `anthropic`.
  - Default model: `claude-opus-5`, configurable through `CONTEXTBRIDGE_LLM_MODEL`. Choosing a cheaper model is the user's decision; we don't downgrade for cost.
  - Output is schema-constrained with `output_config.format` using the `ExtractionResult` JSON Schema.
  - No sampling parameters and no tools.
  - Handle `stop_reason == "refusal"`: the chunk is recorded as failed with a clear reason, and server-side refusal fallbacks are enabled as Anthropic recommends for Opus 5. Exact request shapes are checked against the SDK docs in Phase 6.
- **`OpenAICompatibleProvider`:** uses JSON-schema structured output where the endpoint supports it. That support is verified in Phase 6.
- **All providers:** our own Pydantic validation plus one repair retry is **the** guarantee. Output is deterministic by construction (validated schema), not by sampling settings.
- **Defense D1 is reworded:** "The extraction LLM is called with no tools, a fixed versioned system prompt, and schema-constrained output." The "temperature 0" wording is dropped.

## Consequences

- There is no reproducibility claim based on temperature.
- Golden extraction tests use the heuristic provider or recorded responses, so they don't depend on a live model.
