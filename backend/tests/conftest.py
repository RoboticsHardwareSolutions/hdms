"""Фикстуры: unit-тесты без БД; интеграционные — против PostgreSQL из ``HDMS_TEST_DATABASE_URL``.

Схема поднимается alembic-миграцией один раз за сессию; каждый тест работает в транзакции,
которая откатывается, поэтому тесты независимы и повторяемы.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from hdms.api.deps import get_db, get_settings
from hdms.core.config import Settings
from hdms.db.migrate import upgrade_to_head
from hdms.db.session import make_test_engine
from hdms.main import create_app

TEST_DB_URL = os.environ.get("HDMS_TEST_DATABASE_URL", "")


def _reachable(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    if not TEST_DB_URL:
        pytest.skip("HDMS_TEST_DATABASE_URL не задан — интеграционные тесты пропущены")
    eng = make_test_engine(TEST_DB_URL)
    if not _reachable(eng):
        pytest.skip("тестовая БД недоступна — выполните task dev:up")
    upgrade_to_head(TEST_DB_URL, engine=eng)
    yield eng
    eng.dispose()


@pytest.fixture
def tx_conn(engine: Engine) -> Iterator[Engine]:
    """Соединение с открытой транзакцией — откатывается после теста."""
    conn = engine.connect()
    tx = conn.begin()
    try:
        yield conn
    finally:
        tx.rollback()
        conn.close()


@pytest.fixture
def session(tx_conn: Engine) -> Iterator[Session]:
    s = Session(bind=tx_conn, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        env="test",
        database_url=TEST_DB_URL or "postgresql+psycopg://invalid/invalid",
        token_pepper="test-pepper",
        emergency_admin_login="admin",
        emergency_admin_password="test-admin",
        emergency_admin_roles=("admin",),
        docs_enabled=True,
        storage_backend="local",
        storage_local_root=tmp_path / "files",
        _env_file=None,
    )


@pytest.fixture
def client(settings: Settings, session: Session) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    def _db() -> Iterator[Session]:
        try:
            yield session
        except Exception:
            session.rollback()  # откат к savepoint — следующий запрос работает с чистой сессией
            raise

    app.dependency_overrides[get_db] = _db
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def engineer_client(session: Session) -> Iterator[TestClient]:
    """Пользователь только с ролью инженера (без admin)."""
    from hdms.api.deps import get_db, get_settings
    from hdms.main import create_app

    settings = Settings(
        env="test",
        database_url="postgresql+psycopg://invalid/invalid",
        token_pepper="test-pepper",
        emergency_admin_login="engineer",
        emergency_admin_password="eng-token",
        emergency_admin_roles=("engineer",),
        _env_file=None,
    )
    if TEST_DB_URL:
        settings = settings.model_copy(update={"database_url": TEST_DB_URL})
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings

    def _db() -> Iterator[Session]:
        try:
            yield session
        except Exception:
            session.rollback()  # откат к savepoint — следующий запрос работает с чистой сессией
            raise

    app.dependency_overrides[get_db] = _db
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
