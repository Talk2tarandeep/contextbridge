# contextbridge-core

The single home of ContextBridge business logic ([ADR-001](../../docs/adr/001-modular-monolith-and-port.md)).

Phase 1 ships only `contextbridge_core.schema`, the canonical context schema from [PLAN §7](../../docs/PLAN.md).

```bash
# Validate a context file and print its content hash
python -m contextbridge_core.schema validate content tests/fixtures/contexts/sentinelpay_content.json

# Export JSON Schemas (used later to generate frontend types and LLM output schemas)
python -m contextbridge_core.schema export --out packages/core/schemas
```
