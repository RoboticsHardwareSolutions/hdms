"""Аутентификация: вход по LDAP (REQ-ROLE-03), сеанс UI в cookie, токены скриптов (REQ-ROLE-02)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from hdms.api.deps import Principal, get_db, get_directory, get_settings
from hdms.core.config import Settings
from hdms.core.ldap import LdapDirectory
from hdms.core.principal import SESSION_COOKIE
from hdms.core.security import CurrentUser
from hdms.domain.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])

Db = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
Directory = Annotated[LdapDirectory | None, Depends(get_directory)]


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PrincipalOut(BaseModel):
    login: str
    full_name: str
    roles: list[str]
    auth_source: str

    @classmethod
    def of(cls, p: Principal) -> PrincipalOut:
        return cls(
            login=p.login, full_name=p.full_name, roles=list(p.roles), auth_source=p.auth_source
        )


class LoginOut(BaseModel):
    user: PrincipalOut
    expires_at: datetime | None


class TokenIssueIn(BaseModel):
    label: str | None = Field(default=None, max_length=100)


class TokenOut(BaseModel):
    token_id: str
    token: str | None = None  # только при выпуске — показывается один раз
    label: str | None
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None


def _service(db: Session, settings: Settings, directory: LdapDirectory | None) -> AuthService:
    return AuthService(db, settings, directory)


@router.post("/login", operation_id="login", response_model=LoginOut)
def login(
    body: LoginIn, response: Response, db: Db, settings: SettingsDep, directory: Directory
) -> LoginOut:
    principal, issued = _service(db, settings, directory).login(body.login, body.password)
    response.set_cookie(
        SESSION_COOKIE,
        issued.token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    db.commit()
    return LoginOut(user=PrincipalOut.of(principal), expires_at=issued.expires_at)


@router.post("/logout", operation_id="logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request, response: Response, db: Db, settings: SettingsDep, directory: Directory
) -> None:
    _service(db, settings, directory).logout(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    db.commit()


@router.get("/me", operation_id="authMe", response_model=PrincipalOut)
def me(user: CurrentUser) -> PrincipalOut:
    return PrincipalOut.of(user)


@router.post(
    "/tokens",
    operation_id="issueToken",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
)
def issue_token(
    body: TokenIssueIn, user: CurrentUser, db: Db, settings: SettingsDep, directory: Directory
) -> TokenOut:
    """Персональный токен для скриптов (REQ-ROLE-02): показывается один раз, хранится хешем."""
    issued = _service(db, settings, directory).issue_api_token(user, body.label)
    db.commit()
    return TokenOut(
        token_id=issued.token_id,
        token=issued.token,
        label=issued.label,
        created_at=issued.created_at,
        expires_at=issued.expires_at,
        last_used_at=None,
    )


@router.get("/tokens", operation_id="listTokens", response_model=list[TokenOut])
def list_tokens(
    user: CurrentUser, db: Db, settings: SettingsDep, directory: Directory
) -> list[dict[str, Any]]:
    return _service(db, settings, directory).list_tokens(user)


@router.delete(
    "/tokens/{token_id}", operation_id="revokeToken", status_code=status.HTTP_204_NO_CONTENT
)
def revoke_token(
    token_id: str, user: CurrentUser, db: Db, settings: SettingsDep, directory: Directory
) -> None:
    _service(db, settings, directory).revoke_token(user, token_id)
    db.commit()


@router.get("/roles", operation_id="authRoles")
def roles() -> dict[str, list[str]]:
    return {"roles": ["reader", "engineer", "approver", "admin"]}
