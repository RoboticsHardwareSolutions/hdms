"""Общие зависимости FastAPI. Тесты подменяют их через ``app.dependency_overrides``."""

from __future__ import annotations

from hdms.core.config import Settings, get_settings
from hdms.core.security import CurrentUser, Principal, get_current_user, require_roles
from hdms.db.session import get_db

__all__ = [
    "CurrentUser",
    "Principal",
    "Settings",
    "get_current_user",
    "get_db",
    "get_settings",
    "require_roles",
]
