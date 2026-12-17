"""Seed идемпотентен: повторный запуск не дублирует и не падает. Имя файла — чтобы идти перед round-trip."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from hdms.seed import GROUPS, LDAP_ROLES, seed

pytestmark = pytest.mark.integration


def test_seed_is_idempotent(engine) -> None:  # type: ignore[no-untyped-def]
    url = engine.url.render_as_string(hide_password=False)
    seed(url, "seed-admin")
    seed(url, "seed-admin")  # второй запуск — без ошибок и дублей
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT count(*) FROM project WHERE project_code = 'GA'")
            ).scalar_one()
            == 1
        )
        assert conn.execute(
            text("SELECT count(*) FROM item_group WHERE project_code = 'GA'")
        ).scalar_one() == len(GROUPS)
        assert conn.execute(text("SELECT count(*) FROM ldap_group_role")).scalar_one() >= len(
            LDAP_ROLES
        )
        assert (
            conn.execute(
                text("SELECT count(*) FROM app_user WHERE login = 'seed-admin'")
            ).scalar_one()
            == 1
        )
    with engine.begin() as conn:  # очистка: дальше тесты сами создают проект GA в своих транзакциях
        conn.execute(
            text(
                "DELETE FROM ldap_group_role WHERE group_dn LIKE 'cn=hdms-%,ou=groups,dc=hdms,dc=local'"
            )
        )
        conn.execute(text("DELETE FROM item_group WHERE project_code = 'GA'"))
        conn.execute(text("DELETE FROM project WHERE project_code = 'GA'"))
        conn.execute(text("DELETE FROM app_user WHERE login = 'seed-admin'"))
