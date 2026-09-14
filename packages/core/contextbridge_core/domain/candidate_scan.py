"""Stage 9 of the ingestion pipeline (PLAN §9.1): scan every extracted candidate for injection
patterns and leaked secrets. A hit of medium+ severity, or any secret, flags that candidate's ref
for QUARANTINE in ``domain.merge`` regardless of how it would otherwise have been classified
(§9.5's "any candidate" rule, which overrides everything else).

By the time a candidate reaches here, the *source* text was already redacted (stage 2), so a secret
surviving into a candidate means the provider fabricated or reformatted one — still worth
quarantining defensively.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

from contextbridge_core.domain import injection
from contextbridge_core.domain.merge.candidates import iter_candidates
from contextbridge_core.domain.redact import redact
from contextbridge_core.schema.extraction import ExtractionResult

_QUARANTINE_SEVERITIES: Final = frozenset({"medium", "high"})


@dataclass(frozen=True)
class CandidateScan:
    flagged_refs: frozenset[str]
    findings: list[injection.InjectionFinding]


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def scan_candidates(ext: ExtractionResult) -> CandidateScan:
    flagged: set[str] = set()
    findings: list[injection.InjectionFinding] = []
    for candidate in iter_candidates(ext):
        text = "\n".join(_strings(candidate.value.model_dump(mode="python")))
        hits = injection.scan(text)
        findings.extend(hits)
        if any(hit.severity in _QUARANTINE_SEVERITIES for hit in hits) or redact(text).total:
            flagged.add(candidate.ref)
    return CandidateScan(flagged_refs=frozenset(flagged), findings=findings)
