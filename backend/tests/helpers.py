"""Общие помощники тестов (tests/ — не пакет; импортируется как `helpers` благодаря conftest в rootdir)."""

from __future__ import annotations

import os
from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from hdms.api.deps import get_db, get_directory, get_settings
from hdms.core.config import Settings
from hdms.main import create_app

TEST_DB_URL = os.environ.get("HDMS_TEST_DATABASE_URL", "")
DEFAULT = object()  # «не подменять зависимость каталога LDAP»


def _make_client(settings: Settings, session: Session, directory: object = DEFAULT) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    def _db() -> Iterator[Session]:
        try:
            yield session
        except Exception:
            session.rollback()  # откат к savepoint — следующий запрос работает с чистой сессией
            raise

    app.dependency_overrides[get_db] = _db
    if directory is not DEFAULT:
        app.dependency_overrides[get_directory] = lambda: directory
    return TestClient(app, raise_server_exceptions=False)
