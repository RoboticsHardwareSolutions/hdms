"""Аутентификация и авторизация. Каркас: Bearer-токен аварийного администратора.

MVP-1 заменит проверку в :func:`get_current_user` на поиск хеша в ``auth_token``
(``api`` — токены скриптов, ``session`` — сеанс UI), LDAP-вход и группы → роли
(``ldap_group_role``). Контракт — :class:`Principal` и зависимости — не изменится.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header

from hdms.core.config import Role, Settings, get_settings
from hdms.core.errors import ApiError


def hash_token(token: str, pepper: str) -> str:
    """Хеш токена для хранения: sha256(pepper ‖ token) — токен высокоэнтропийный, соли не нужно."""
    return hashlib.sha256((pepper + token).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Principal:
    """Текущий пользователь запроса."""

    login: str
    roles: tuple[Role, ...]
    user_id: int | None = None  # None — пока нет записи в app_user (аварийный админ из env)


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Dependency: пользователь из ``Authorization: Bearer <token>``.

    Пока принимает только токен аварийного администратора из настроек; сравнение —
    по хешам с постоянным временем выполнения.
    """
    token = _bearer_token(authorization)
    if token is None:
        raise ApiError(
            401, "FORBIDDEN", "Требуется аутентификация", headers={"WWW-Authenticate": "Bearer"}
        )
    presented = hash_token(token, settings.token_pepper)
    expected = hash_token(settings.emergency_admin_password, settings.token_pepper)
    if settings.emergency_admin_password and hmac.compare_digest(presented, expected):
        return Principal(
            login=settings.emergency_admin_login,
            roles=settings.emergency_admin_roles,
        )
    raise ApiError(
        401, "FORBIDDEN", "Недействительный токен", headers={"WWW-Authenticate": "Bearer"}
    )


CurrentUser = Annotated[Principal, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[..., Principal]:
    """Фабрика зависимостей: ``Annotated[Principal, Depends(require_roles("admin"))]``.

    Роль проверяется на эндпоинте (REQ-NF-03).
    """

    def _checker(user: CurrentUser) -> Principal:
        if not any(role in user.roles for role in roles):
            raise ApiError(403, "FORBIDDEN", "Недостаточно прав")
        return user

    return _checker
