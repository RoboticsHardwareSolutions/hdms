"""Principal и хеш токена — модуль без зависимостей (auth/service и security не циклятся)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

SESSION_COOKIE = "hdms_session"


@dataclass(frozen=True)
class Principal:
    """Текущий пользователь запроса."""

    login: str
    roles: tuple[str, ...]
    user_id: int | None = None  # None — аварийный админ из настроек (без записи в app_user)
    full_name: str = ""
    auth_source: str = "local"


def hash_token(token: str, pepper: str) -> str:
    """Хеш токена для хранения: sha256(pepper ‖ token) — токен высокоэнтропийный, соли не нужно."""
    return hashlib.sha256((pepper + token).encode("utf-8")).hexdigest()
