"""Схема = Приложение A ТЗ: все таблицы, индексы и версия alembic."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    "alembic_version",
    "app_user",
    "auth_token",
    "ldap_group_role",
    "project",
    "item_group",
    "item_counter",
    "component",
    "item_master",
    "item_revision",
    "revision_file",
    "structure_line",
    "product_line",
    "product_merge_rule",
    "option_group",
    "product_option",
    "configuration",
    "audit_log",
}

EXPECTED_INDEXES = {
    "uq_one_draft",
    "uq_rev_tag",
    "ix_rev_resolve",
    "uq_sl_item",
    "uq_sl_comp",
    "uq_item_master_designation",
    "ix_pl_effective",
    "ix_pmr_effective",
    "ix_audit_entity",
    "ix_audit_entity_key",
    "ix_auth_token_user",
}


def _table_names(conn: Connection) -> set[str]:
    return set(
        conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
        ).scalars()
    )


def _index_names(conn: Connection) -> set[str]:
    return set(
        conn.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname='public'")).scalars()
    )


def test_all_tables_exist(tx_conn: Connection) -> None:
    assert _table_names(tx_conn) >= EXPECTED_TABLES, EXPECTED_TABLES - _table_names(tx_conn)


def test_indexes_exist(tx_conn: Connection) -> None:
    names = _index_names(tx_conn)
    assert names >= EXPECTED_INDEXES, EXPECTED_INDEXES - names


def test_component_mpn_is_unique_constraint(tx_conn: Connection) -> None:
    # REQ-ART-09: MPN хранится нормализованным и уникален — обычный UNIQUE, а не индекс по выражению
    count = tx_conn.execute(
        text(
            "SELECT count(*) FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY (c.conkey) "
            "WHERE t.relname = 'component' AND c.contype = 'u' AND a.attname = 'mpn'"
        )
    ).scalar_one()
    assert count == 1


def test_alembic_head(tx_conn: Connection) -> None:
    from alembic.script import ScriptDirectory

    from hdms.db.migrate import alembic_config

    head = ScriptDirectory.from_config(alembic_config("")).get_current_head()
    assert tx_conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == head
