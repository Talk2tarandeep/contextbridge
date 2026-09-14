"""Sign-in routes (PLAN §14.1, ADR-010).

The session lives in an httpOnly, SameSite=Strict cookie.
"""

from typing import Annotated

from fastapi import APIRouter, Query, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from contextbridge_api.deps import ActorDep, ContextDep, PortDep, SettingsDep
from contextbridge_api.headers import SESSION_COOKIE
from contextbridge_api.settings import ApiSettings
from contextbridge_core.schema.auth import SessionIssued, UserInfo
from contextbridge_core.schema.tokens import TokenCreated, TokenCreateRequest, TokenSummary

router = APIRouter(prefix="/auth", tags=["auth"])


class CodeExchange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=200)


class PasswordLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


def _set_session_cookie(response: Response, session: SessionIssued, settings: ApiSettings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        session.token,
        expires=session.expires_at,
        path="/",
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
    )


@router.get("/local/callback", response_class=RedirectResponse, status_code=303)
def local_callback(
    code: Annotated[str, Query(min_length=1, max_length=200)],
    port: PortDep,
    settings: SettingsDep,
    ctx: ContextDep,
) -> RedirectResponse:
    """Target of the sign-in link printed by `manage serve`: exchanges the code, sets the
    cookie, and redirects so the code does not stay in the address bar."""
    session = port.exchange_login_code(code, ctx)
    response = RedirectResponse(settings.post_login_redirect, status_code=303)
    _set_session_cookie(response, session, settings)
    return response


@router.post("/local/exchange")
def local_exchange(
    body: CodeExchange, response: Response, port: PortDep, settings: SettingsDep, ctx: ContextDep
) -> UserInfo:
    session = port.exchange_login_code(body.code, ctx)
    _set_session_cookie(response, session, settings)
    return session.user


@router.post("/login")
def login(
    body: PasswordLogin, response: Response, port: PortDep, settings: SettingsDep, ctx: ContextDep
) -> UserInfo:
    session = port.login_with_password(body.email, body.password, ctx)
    _set_session_cookie(response, session, settings)
    return session.user


@router.post("/logout", status_code=204)
def logout(response: Response, settings: SettingsDep) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, samesite="strict", secure=settings.cookie_secure
    )


@router.get("/me")
def me(actor: ActorDep, port: PortDep) -> UserInfo:
    return port.get_me(actor)


@router.get("/tokens")
def list_tokens(actor: ActorDep, port: PortDep) -> list[TokenSummary]:
    return port.list_tokens(actor)


@router.post("/tokens", status_code=201)
def create_token(body: TokenCreateRequest, actor: ActorDep, port: PortDep) -> TokenCreated:
    return port.create_token(actor, body)


@router.delete("/tokens/{token_id}", status_code=204)
def revoke_token(token_id: str, actor: ActorDep, port: PortDep) -> None:
    port.revoke_token(actor, token_id)
