"""Alembic environment. URL — из main option (задаёт hdms.db.migrate) или из HDMS_DATABASE_URL.

ORM-модели появятся в MVP-1; до тех пор ``target_metadata = None`` и
``alembic revision --autogenerate`` запрещён: с пустым metadata он сгенерирует DROP всех таблиц.
"""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from hdms.core.config import get_settings

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Пакет доступен и через editable-установку uv, и в образе; на случай запуска без установки:
_src = Path(__file__).resolve().parents[3]  # backend/src
if _src.is_dir() and str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

url = config.get_main_option("sqlalchemy.url") or get_settings().database_url
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

target_metadata = None  # MVP-1: Base.metadata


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
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
