"""Dev-данные: аварийный админ, проект ``GA`` и группы из сценария приёмки (ТЗ §14, шаг 1).

Идемпотентно (ON CONFLICT DO NOTHING). В prod запускается только с ``--force``.
"""

from __future__ import annotations

import logging
import sys

from sqlalchemy import create_engine, text

from hdms.core.config import get_settings

log = logging.getLogger(__name__)

#: «группа LDAP → роль» для dev-каталога (deploy/openldap/ldif), REQ-ROLE-03
LDAP_ROLES: tuple[tuple[str, str], ...] = (
    ("cn=hdms-reader,ou=groups,dc=hdms,dc=local", "reader"),
    ("cn=hdms-engineer,ou=groups,dc=hdms,dc=local", "engineer"),
    ("cn=hdms-approver,ou=groups,dc=hdms,dc=local", "approver"),
    ("cn=hdms-admin,ou=groups,dc=hdms,dc=local", "admin"),
)

#: (project, type, group, title) — ровно как в §14 и примерах §8.5
GROUPS: tuple[tuple[str, str, str, str], ...] = (
    ("GA", "P", "A1", "Продукты"),
    ("GA", "A", "GF", "Сборки рамы"),
    ("GA", "D", "32", "Детали"),
    ("GA", "E", "AV", "Схемы автоматики"),
    ("GA", "B", "ZY", "Платы"),
    ("GA", "C", "BN", "Кабельные сборки"),
)


def seed(
    database_url: str, admin_login: str, admin_full_name: str = "Аварийный администратор"
) -> None:
    engine = create_engine(database_url, pool_pre_ping=True)
    with engine.begin() as conn:
        admin_id = conn.execute(
            text(
                """
                INSERT INTO app_user (login, full_name, roles, auth_source)
                VALUES (:login, :full_name, '{admin}', 'local')
                ON CONFLICT (login) DO UPDATE SET auth_source = EXCLUDED.auth_source
                RETURNING user_id
                """
            ),
            {"login": admin_login, "full_name": admin_full_name},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO project (project_code, title) VALUES ('GA', 'GA') "
                "ON CONFLICT DO NOTHING"
            )
        )
        for group_dn, role in LDAP_ROLES:
            conn.execute(
                text(
                    "INSERT INTO ldap_group_role (group_dn, role, updated_by) "
                    "VALUES (:dn, :r, :u) ON CONFLICT DO NOTHING"
                ),
                {"dn": group_dn, "r": role, "u": admin_id},
            )
        for project, item_type, group, title in GROUPS:
            conn.execute(
                text(
                    """
                    INSERT INTO item_group (project_code, item_type, group_code, title)
                    VALUES (:p, :t, :g, :title)
                    ON CONFLICT DO NOTHING
                    """
                ),
                {"p": project, "t": item_type, "g": group, "title": title},
            )
    engine.dispose()
    log.info(
        "Seed выполнен: admin=%s (user_id=%s), проект GA, групп: %d, ролей LDAP: %d",
        admin_login,
        admin_id,
        len(GROUPS),
        len(LDAP_ROLES),
    )


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    if settings.env == "prod" and "--force" not in argv:
        print("seed в prod запускается только с --force", file=sys.stderr)
        return 1
    seed(settings.database_url, settings.emergency_admin_login)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
