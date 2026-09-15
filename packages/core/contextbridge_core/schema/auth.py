"""Authentication and authorization DTOs passed across ``ContextBridgePort`` (PLAN §18.3-18.4)."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from contextbridge_core.schema.primitives import (
    CBModel,
    ItemId,
    Text40,
    Text100,
    UTCDateTime,
    expect_prefix,
)

Role = Literal["owner", "editor", "viewer"]
TokenPermission = Literal["read", "propose", "write", "admin"]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[^@\s]{1,64}@[^@\s]{1,189}$",
    ),
]


class UserInfo(CBModel):
    id: ItemId
    email: Email
    display_name: Text100
    is_local_owner: bool

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.id, "usr", "id")
        return self


class Actor(CBModel):
    """Who is calling. Every port method that touches project data receives one."""

    kind: Literal["user", "token", "system"]
    user_id: ItemId | None = None
    token_id: ItemId | None = None
    scope_project_id: ItemId | None = None
    token_permission: TokenPermission | None = None
    session_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _check(self) -> Self:
        expect_prefix(self.user_id, "usr", "user_id")
        expect_prefix(self.token_id, "tok", "token_id")
        expect_prefix(self.scope_project_id, "prj", "scope_project_id")
        if self.kind != "system" and self.user_id is None:
            raise ValueError("user and token actors must have a user_id")
        if (self.kind == "token") != (self.token_id is not None):
            raise ValueError("token_id must be set if and only if kind is 'token'")
        return self


class RequestContext(CBModel):
    """Transport facts the core needs for rate limiting and audit. Never used for authorization."""

    request_id: Text40
    client_ip: str | None = Field(default=None, max_length=45)
    user_agent: str | None = Field(default=None, max_length=200)


class LoginLinkIssued(CBModel):
    """A single-use local sign-in code. Only its hash is stored."""

    code: str = Field(repr=False)
    expires_at: UTCDateTime


class SessionIssued(CBModel):
    """A signed session token for the web cookie. Never logged.

    ``refresh_token`` is set only for cloud password sign-in (PLAN §18.3): local sign-in links
    keep the single 8-hour session with no refresh token.
    """

    token: str = Field(repr=False)
    expires_at: UTCDateTime
    user: UserInfo
    refresh_token: str | None = Field(default=None, repr=False)
    refresh_expires_at: UTCDateTime | None = None


class HealthStatus(CBModel):
    status: Literal["ok"]
    version: Text40
    mode: Literal["local", "cloud"]
    schema_version: Text40
