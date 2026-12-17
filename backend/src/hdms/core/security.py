"""Аутентификация и авторизация: токен (Bearer или cookie) → Principal; роли на эндпоинте."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from hdms.core.config import Role, Settings, get_settings
from hdms.core.errors import ApiError
from hdms.core.ldap import LdapDirectory, get_directory
from hdms.core.principal import SESSION_COOKIE, Principal, hash_token  # noqa: F401 — реэкспорт
from hdms.db.session import get_db
from hdms.domain.auth.service import AuthService


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def get_current_user(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    directory: Annotated[LdapDirectory | None, Depends(get_directory)],
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Dependency: пользователь из ``Authorization: Bearer <token>`` или cookie ``hdms_session``.

    Проверка токена, срока, блокировки в LDAP (REQ-NF-03) — в :class:`AuthService`.
    """
    raw = _bearer_token(authorization) or request.cookies.get(SESSION_COOKIE)
    if raw is None:
        raise ApiError(
            401, "FORBIDDEN", "Требуется аутентификация", headers={"WWW-Authenticate": "Bearer"}
        )
    return AuthService(db, settings, directory).authenticate(raw)


CurrentUser = Annotated[Principal, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[..., Principal]:
    """Фабрика зависимостей: ``Depends(require_roles("admin"))`` — роль на эндпоинте (REQ-NF-03)."""

    def _checker(user: CurrentUser) -> Principal:
        if not any(role in user.roles for role in roles):
            raise ApiError(403, "FORBIDDEN", "Недостаточно прав")
        return user

    return _checker
