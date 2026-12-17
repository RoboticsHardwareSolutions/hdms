"""Ограничения DDL Приложения A, которые нельзя проверить статически: они падают в рантайме."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration


@pytest.fixture
def basics(session: Session) -> dict[str, int]:
    """Минимальные справочники: пользователь, проект GA, группа D/32."""
    uid = session.execute(
        text("INSERT INTO app_user (login, full_name) VALUES ('u1', 'User One') RETURNING user_id")
    ).scalar_one()
    session.execute(text("INSERT INTO project (project_code, title) VALUES ('GA', 'GA')"))
    for t, g in (("D", "32"), ("A", "GF")):
        session.execute(
            text(
                "INSERT INTO item_group (project_code, item_type, group_code, title) "
                "VALUES ('GA', :t, :g, 'Группа')"
            ),
            {"t": t, "g": g},
        )
    return {"user_id": uid}


def _item(session: Session, user_id: int, seq: int, item_type: str = "D", group: str = "32") -> int:
    return session.execute(
        text(
            "INSERT INTO item_master (project_code, item_type, group_code, sequence_number, name, created_by) "
            "VALUES ('GA', :t, :g, :seq, 'Деталь', :u) RETURNING item_id"
        ),
        {"t": item_type, "g": group, "seq": seq, "u": user_id},
    ).scalar_one()


def _revision(
    session: Session, item_id: int, user_id: int, code: str = "01", status: str = "In_Development"
) -> int:
    return session.execute(
        text(
            "INSERT INTO item_revision (item_id, revision_code, status, created_by) "
            "VALUES (:i, :c, :s, :u) RETURNING revision_id"
        ),
        {"i": item_id, "c": code, "s": status, "u": user_id},
    ).scalar_one()


def test_display_sku_is_generated(basics: dict[str, int], session: Session) -> None:
    item = _item(session, basics["user_id"], 2)
    assert (
        session.execute(
            text("SELECT display_sku FROM item_master WHERE item_id = :i"), {"i": item}
        ).scalar_one()
        == "GAD.32.00002"
    )


def test_structure_line_needs_exactly_one_child(basics: dict[str, int], session: Session) -> None:
    item = _item(
        session, basics["user_id"], 1, item_type="A", group="GF"
    )  # состав есть только у A/E/B/C
    rev = _revision(session, item, basics["user_id"])
    with pytest.raises(IntegrityError, match="chk_one_child"), session.begin_nested():
        session.execute(
            text(
                "INSERT INTO structure_line (parent_rev_id, quantity, source_system) VALUES (:r, 1, 'MANUAL')"
            ),
            {"r": rev},
        )


def test_only_one_draft_per_item(basics: dict[str, int], session: Session) -> None:
    item = _item(session, basics["user_id"], 3)
    _revision(session, item, basics["user_id"], "01")
    with pytest.raises(IntegrityError, match="uq_one_draft"), session.begin_nested():
        _revision(session, item, basics["user_id"], "02")


def test_source_commit_accepts_sha1_and_sha256_only(
    basics: dict[str, int], session: Session
) -> None:
    item = _item(session, basics["user_id"], 4)
    ok = _revision(session, item, basics["user_id"], "01")
    session.execute(
        text("UPDATE item_revision SET source_commit = :c WHERE revision_id = :r"),
        {"c": "a" * 40, "r": ok},
    )
    session.execute(
        text("UPDATE item_revision SET source_commit = :c WHERE revision_id = :r"),
        {"c": "b" * 64, "r": ok},
    )
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            text("UPDATE item_revision SET source_commit = :c WHERE revision_id = :r"),
            {"c": "c" * 41, "r": ok},
        )


def test_audit_log_needs_id_or_key(basics: dict[str, int], session: Session) -> None:
    with pytest.raises(IntegrityError, match="chk_audit_target"), session.begin_nested():
        session.execute(text("INSERT INTO audit_log (entity, action) VALUES ('project', 'create')"))
    with pytest.raises(IntegrityError, match="chk_audit_target"), session.begin_nested():
        session.execute(
            text(
                "INSERT INTO audit_log (entity, entity_id, entity_key, action) VALUES ('x', 1, 'k', 'a')"
            )
        )
    session.execute(
        text(
            "INSERT INTO audit_log (entity, entity_key, action) VALUES ('project', 'GA', 'create')"
        )
    )
    session.execute(
        text(
            "INSERT INTO audit_log (entity, entity_id, action) VALUES ('item_master', 1, 'create')"
        )
    )


def test_component_mpn_is_unique(basics: dict[str, int], session: Session) -> None:
    session.execute(
        text(
            "INSERT INTO component (mpn, description, created_by) VALUES ('17HS4401', 'Двигатель', :u)"
        ),
        {"u": basics["user_id"]},
    )
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            text("INSERT INTO component (mpn, description) VALUES ('17HS4401', 'Дубль')")
        )


def test_auth_token_kind_is_checked(basics: dict[str, int], session: Session) -> None:
    session.execute(
        text(
            "INSERT INTO auth_token (token_hash, user_id, kind, label) VALUES (:h, :u, 'api', 'kompas')"
        ),
        {"h": "0" * 64, "u": basics["user_id"]},
    )
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            text("INSERT INTO auth_token (token_hash, user_id, kind) VALUES (:h, :u, 'bad')"),
            {"h": "1" * 64, "u": basics["user_id"]},
        )


def test_ldap_group_role_role_is_checked(basics: dict[str, int], session: Session) -> None:
    session.execute(
        text(
            "INSERT INTO ldap_group_role (group_dn, role, updated_by) VALUES ('cn=hdms-admin,ou=groups,dc=hdms,dc=local', 'admin', :u)"
        ),
        {"u": basics["user_id"]},
    )
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            text(
                "INSERT INTO ldap_group_role (group_dn, role, updated_by) VALUES ('cn=x', 'root', :u)"
            ),
            {"u": basics["user_id"]},
        )


def test_source_system_codes_are_mcad_ecad_pcb_generic_manual(
    session: Session, basics: dict[str, int]
) -> None:
    """Коды источников (решение 2026-12-18): ECAD — схема, PCB — плата; старые ECAD_QET/ECAD_ALTIUM не принимаются."""
    asm = _item(session, basics["user_id"], 5, item_type="A", group="GF")
    rev = _revision(session, asm, basics["user_id"])
    comp = session.execute(
        text(
            "INSERT INTO component (mpn, description) VALUES ('SRC-1', 'Проверка кодов') RETURNING component_id"
        )
    ).scalar_one()
    insert = text(
        "INSERT INTO structure_line (parent_rev_id, component_id, quantity, source_system) VALUES (:r, :c, 1, :s)"
    )
    delete = text("DELETE FROM structure_line WHERE parent_rev_id = :r AND source_system = :s")
    for code in ("MCAD", "ECAD", "PCB", "GENERIC", "MANUAL"):
        with session.begin_nested():
            session.execute(insert, {"r": rev, "c": comp, "s": code})
            session.execute(delete, {"r": rev, "s": code})
    for old in ("ECAD_QET", "ECAD_ALTIUM"):
        with pytest.raises(IntegrityError, match="source_system"), session.begin_nested():
            session.execute(insert, {"r": rev, "c": comp, "s": old})
