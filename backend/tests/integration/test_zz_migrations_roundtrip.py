"""Миграции: downgrade до base и upgrade до head выполняются чисто (downgrade 0001 был сломан — ревью №5).

Имя файла — чтобы тест шёл последним: он пересоздаёт схему тестовой БД.
"""

from __future__ import annotations

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text

from hdms.db.migrate import alembic_config

pytestmark = pytest.mark.integration


def test_downgrade_to_base_and_upgrade_to_head(engine) -> None:  # type: ignore[no-untyped-def]
    url = engine.url.render_as_string(hide_password=False)
    cfg = alembic_config(url)
    head = ScriptDirectory.from_config(cfg).get_current_head()
    command.downgrade(cfg, "base")
    with engine.connect() as conn:
        tables = (
            conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            )
            .scalars()
            .all()
        )
    assert "item_master" not in tables
    assert "app_user" not in tables
    # по шагам вверх: каждая миграция применяет своё
    script = ScriptDirectory.from_config(cfg)
    for step in script.walk_revisions(base="base", head="head"):
        command.upgrade(cfg, step.revision)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == head
        assert (
            "product_merge_rule"
            in conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            )
            .scalars()
            .all()
        )
