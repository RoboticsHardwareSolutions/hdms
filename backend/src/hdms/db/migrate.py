"""Миграции при старте сервиса: ``pg_advisory_lock`` + ``alembic upgrade head``.

Lock гарантирует, что при нескольких репликах миграцию выполнит один процесс.
Вызывается из entrypoint контейнера и из тестов (через :func:`upgrade_to_head`).
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

from hdms.core.config import get_settings

log = logging.getLogger(__name__)

LOCK_KEY = 727005  # произвольный постоянный ключ advisory-lock для HDMS


def alembic_config(database_url: str) -> Config:
    """Конфиг Alembic без ini-файла: миграции лежат внутри пакета и едут с образом."""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


def upgrade_to_head(database_url: str, engine: Engine | None = None) -> None:
    own_engine = engine is None
    eng = engine or create_engine(database_url, pool_pre_ping=True)
    with eng.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": LOCK_KEY})
        try:
            command.upgrade(alembic_config(database_url), "head")
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    if own_engine:
        eng.dispose()


def run_migrations() -> None:
    url = get_settings().database_url
    log.info("Применяем миграции (alembic upgrade head)")
    upgrade_to_head(url)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    run_migrations()
