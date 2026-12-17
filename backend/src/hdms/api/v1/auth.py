"""Аутентификация. Каркас: только текущий пользователь; вход по LDAP и токены — MVP-1."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from hdms.api.deps import Principal, require_roles
from hdms.core.config import Role
from hdms.core.errors import AUTH_RESPONSES, ApiError
from hdms.core.security import CurrentUser

router = APIRouter(prefix="/auth", tags=["auth"])


class PrincipalOut(BaseModel):
    login: str
    roles: list[Role]


@router.get("/me", operation_id="authMe", response_model=PrincipalOut, responses=AUTH_RESPONSES)
def me(user: CurrentUser) -> PrincipalOut:
    return PrincipalOut(login=user.login, roles=list(user.roles))


@router.post(
    "/login",
    operation_id="authLogin",
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
    summary="Вход по LDAP — MVP-1",
)
def login() -> None:
    raise ApiError(501, "NOT_IMPLEMENTED", "Вход по LDAP появится в MVP-1")


@router.get("/roles", operation_id="authRoles", responses=AUTH_RESPONSES)
def roles(_: Annotated[Principal, Depends(require_roles("admin"))]) -> dict[str, list[str]]:
    """Пример проверки роли на эндпоинте (REQ-NF-03)."""
    return {"roles": ["reader", "engineer", "approver", "admin"]}
