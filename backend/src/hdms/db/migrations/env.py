"""Alembic environment. URL — из main option (задаёт hdms.db.migrate) или из HDMS_DATABASE_URL.

``target_metadata = Base.metadata`` — все модели Приложения A;
``alembic check`` в CI сверяет модель с базой.
"""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path
from typing import Any

from alembic import context
from sqlalchemy import Index, engine_from_config, pool

from hdms.core.config import get_settings
from hdms.db import models  # noqa: F401  — регистрирует все таблицы в metadata
from hdms.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Пакет доступен и через editable-установку uv, и в образе; на случай запуска без установки:
_src = Path(__file__).resolve().parents[3]  # backend/src
if _src.is_dir() and str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

url = config.get_main_option("sqlalchemy.url") or get_settings().database_url
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

target_metadata = Base.metadata


def _include_object(obj: Any, name: Any, type_: Any, reflected: Any, compare_to: Any) -> bool:
    # trgm-индексы заданы выражением: PostgreSQL нормализует текст иначе, чем модель
    is_trgm = (
        type_ == "index" and isinstance(obj, Index) and obj.name and str(obj.name).endswith("_trgm")
    )
    return not is_trgm


def run_migrations_offline() -> None:
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            # trgm-индексы заданы выражением: PostgreSQL нормализует текст иначе, чем модель
            include_object=_include_object,
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
