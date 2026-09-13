"""Version metadata and immutable snapshots (PLAN §7.5)."""

from typing import Literal, Self

from pydantic import Field, NonNegativeInt, model_validator

from contextbridge_core.schema.canonical import content_hash
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.primitives import (
    AgentKind,
    CBModel,
    GitSha,
    ItemId,
    ProjectSlug,
    Sha256Hex,
    SourceKind,
    Text120,
    Text500,
    TokenMethod,
    UTCDateTime,
    expect_prefix,
)


class TokenEstimate(CBModel):
    """Token counts are always labelled estimates (ADR-011)."""

    value: NonNegativeInt
    method: TokenMethod
    is_estimate: Literal[True] = True


class VersionMeta(CBModel):
    schema_version: Literal["1.0"]
    project_id: ItemId
    project_name: Text120
    project_slug: ProjectSlug
    version: int = Field(ge=1)
    parent_version: int | None
    created_at: UTCDateTime
    source_kind: SourceKind
    session_id: ItemId | None = None
    agent: AgentKind | None = None
    message: Text500 | None = None
    git_head_at_commit: GitSha | None = None
    content_hash: Sha256Hex
    token_estimate: TokenEstimate
    context_quality: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.project_id, "prj", "project_id")
        expect_prefix(self.session_id, "ses", "session_id")
        if self.version == 1 and self.parent_version is not None:
            raise ValueError("version 1 must not have a parent_version")
        if self.version > 1 and self.parent_version != self.version - 1:
            raise ValueError(
                f"parent_version must be {self.version - 1} for version {self.version}"
            )
        return self


def check_hash(meta: VersionMeta, content: ContextContent) -> None:
    """Raise if ``meta.content_hash`` does not match the content (tampering or corruption)."""
    actual = content_hash(content)
    if meta.content_hash != actual:
        raise ValueError(f"meta.content_hash does not match the content (expected {actual})")


class ContextSnapshot(CBModel):
    meta: VersionMeta
    content: ContextContent

    @model_validator(mode="after")
    def _check_hash(self) -> Self:
        check_hash(self.meta, self.content)
        return self
