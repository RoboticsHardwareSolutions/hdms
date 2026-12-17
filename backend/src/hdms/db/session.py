"""Engine и сессии SQLAlchemy (sync + psycopg 3)."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from hdms.core.config import Settings, get_settings

_engines: dict[str, Engine] = {}
_session_factory: sessionmaker[Session] | None = None


def get_engine(settings: Settings | None = None) -> Engine:
    """Engine на URL (кэш по URL — тесты работают с другой базой, не трогая dev).

    ``pool_pre_ping`` переживает перезапуск PostgreSQL.
    """
    cfg = settings or get_settings()
    engine = _engines.get(cfg.database_url)
    if engine is None:
        engine = create_engine(
            cfg.database_url,
            pool_pre_ping=True,
            pool_size=cfg.db_pool_size,
            max_overflow=cfg.db_pool_size,
        )
        _engines[cfg.database_url] = engine
    return engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _session_factory


def ping(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


def get_db() -> Iterator[Session]:
    """FastAPI dependency: сессия на запрос."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def make_test_engine(url: str) -> Engine:
    """Engine без пула для тестов и one-shot-скриптов."""
    return create_engine(url, pool_pre_ping=True, poolclass=NullPool)
