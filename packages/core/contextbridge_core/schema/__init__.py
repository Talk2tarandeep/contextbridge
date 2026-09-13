"""Canonical ContextBridge schema (PLAN §7). The single source of truth for every data shape."""

from contextbridge_core.schema.canonical import canonical_json, content_hash
from contextbridge_core.schema.content import ITEM_SECTIONS, ContextContent, ProjectFields
from contextbridge_core.schema.documents import (
    Architecture,
    ArchitectureComponent,
    Environment,
    TextField,
)
from contextbridge_core.schema.extraction import ExtractionResult
from contextbridge_core.schema.items import (
    Bug,
    Constraint,
    Decision,
    FailedAttempt,
    ImportantFile,
    ItemBase,
    NextAction,
    Preference,
    Provenance,
    Requirement,
    StateNote,
    Task,
    TechStackItem,
)
from contextbridge_core.schema.live import (
    ConflictSummary,
    GitFinding,
    GitStateSummary,
    LiveState,
    ProjectContext,
    QualityReport,
    SessionSummary,
)
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.primitives import SCHEMA_VERSION
from contextbridge_core.schema.snapshot import ContextSnapshot, TokenEstimate, VersionMeta

__all__ = [
    "ITEM_SECTIONS",
    "SCHEMA_VERSION",
    "Architecture",
    "ArchitectureComponent",
    "Bug",
    "ConflictSummary",
    "Constraint",
    "ContextContent",
    "ContextPackage",
    "ContextSnapshot",
    "Decision",
    "Environment",
    "ExtractionResult",
    "FailedAttempt",
    "GitFinding",
    "GitStateSummary",
    "ImportantFile",
    "ItemBase",
    "LiveState",
    "NextAction",
    "Preference",
    "ProjectContext",
    "ProjectFields",
    "Provenance",
    "QualityReport",
    "Requirement",
    "SessionSummary",
    "StateNote",
    "Task",
    "TechStackItem",
    "TextField",
    "TokenEstimate",
    "VersionMeta",
    "canonical_json",
    "content_hash",
]
