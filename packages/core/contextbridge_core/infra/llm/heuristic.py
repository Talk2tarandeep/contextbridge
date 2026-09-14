"""The no-network provider (PLAN §9.1, §5): deterministic, offline, always available."""

import time

from contextbridge_core.domain.heuristic_extract import heuristic_extract
from contextbridge_core.services.interfaces import ProviderResult


class HeuristicProvider:
    name = "heuristic"

    def extract_chunk(
        self, chunk_index: int, chunk_text: str, *, repair_hint: str | None = None
    ) -> ProviderResult:
        started = time.perf_counter()
        extraction = heuristic_extract(chunk_text)
        latency_ms = round((time.perf_counter() - started) * 1000)
        return ProviderResult(
            status="ok", extraction=extraction, input_tokens=None, output_tokens=None,
            latency_ms=latency_ms,
        )  # fmt: skip
