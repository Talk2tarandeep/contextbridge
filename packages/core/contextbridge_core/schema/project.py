"""Project DTOs (PLAN §6.4, §14.1). Administrative metadata — not versioned knowledge (§6.4)."""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, model_validator

from contextbridge_core.schema.primitives import (
    BlankText2000,
    CBModel,
    ItemId,
    ProjectSlug,
    Text120,
    UTCDateTime,
    expect_prefix,
)
from contextbridge_core.schema.text import validate_text

# An absolute filesystem path (local mode only, §6.4). Deeper validation (existence, that it is a
# Git repository) happens where it is used, in Phase 10.
RepoPath = Annotated[str, Field(min_length=1, max_length=1024), AfterValidator(validate_text)]


class ProjectCreateRequest(CBModel):
    name: Text120
    slug: ProjectSlug
    repo_path: RepoPath | None = None
    description: BlankText2000 = ""
    goal: BlankText2000 = ""


class ProjectSummary(CBModel):
    id: ItemId
    slug: ProjectSlug
    name: Text120
    repo_path: RepoPath | None = None
    status: Literal["active", "archived"]
    head_number: int = Field(ge=1)
    # PLAN §15.4: whether a clean AUTO-class MCP write auto-applies (off by default).
    mcp_auto_apply: bool = False
    # PLAN §12.1: the handoff served at the MCP resource `contextbridge://project/handoff/latest`,
    # or None if the owner has never "Published for MCP".
    published_handoff_id: ItemId | None = None
    created_at: UTCDateTime
    last_activity_at: UTCDateTime

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.id, "prj", "id")
        expect_prefix(self.published_handoff_id, "hof", "published_handoff_id")
        return self
