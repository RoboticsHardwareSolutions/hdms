"""Инварианты на уровне СУБД (миграция 0002): неизменность, переходы статусов, вложенность, продукт P."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration


@pytest.fixture
def world(session: Session) -> dict[str, int]:
    """Пользователь, проект, группы, изделия и черновики ревизий для A, D, E, P."""
    s = session
    uid = s.execute(
        text("INSERT INTO app_user (login, full_name) VALUES ('u1', 'User') RETURNING user_id")
    ).scalar_one()
    s.execute(text("INSERT INTO project (project_code, title) VALUES ('GA', 'GA')"))
    for t, g in (("A", "GF"), ("D", "32"), ("E", "AV"), ("P", "A1")):
        s.execute(
            text(
                "INSERT INTO item_group (project_code, item_type, group_code, title) VALUES ('GA', :t, :g, 'g')"
            ),
            {"t": t, "g": g},
        )

    def item(t: str, g: str, seq: int) -> int:
        return s.execute(
            text(
                "INSERT INTO item_master (project_code, item_type, group_code, sequence_number, name, created_by) VALUES ('GA', :t, :g, :seq, 'n', :u) RETURNING item_id"
            ),
            {"t": t, "g": g, "seq": seq, "u": uid},
        ).scalar_one()

    def rev(item_id: int, code: str = "01") -> int:
        return s.execute(
            text(
                "INSERT INTO item_revision (item_id, revision_code, status, created_by) VALUES (:i, :c, 'In_Development', :u) RETURNING revision_id"
            ),
            {"i": item_id, "c": code, "u": uid},
        ).scalar_one()

    comp = s.execute(
        text(
            "INSERT INTO component (mpn, description) VALUES ('X-1', 'Компонент') RETURNING component_id"
        )
    ).scalar_one()
    asm, det, sch, prod = (
        item("A", "GF", 1),
        item("D", "32", 1),
        item("E", "AV", 1),
        item("P", "A1", 1),
    )
    return {
        "user": uid,
        "asm": asm,
        "det": det,
        "sch": sch,
        "prod": prod,
        "asm_rev": rev(asm),
        "det_rev": rev(det),
        "sch_rev": rev(sch),
        "prod_rev": rev(prod),
        "comp": comp,
    }


def test_item_master_is_immutable_and_never_physically_deleted(
    session: Session, world: dict[str, int]
) -> None:
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(
            text("UPDATE item_master SET sequence_number = 2 WHERE item_id = :i"),
            {"i": world["det"]},
        )
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(text("DELETE FROM item_master WHERE item_id = :i"), {"i": world["det"]})


def test_revision_status_transitions_and_delete_rules(
    session: Session, world: dict[str, int]
) -> None:
    rev = world["asm_rev"]
    # Approved → Obsolete минуя Approved нельзя
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(
            text("UPDATE item_revision SET status = 'Obsolete' WHERE revision_id = :r"),
            {"r": rev},
        )
    # chk_approval: Approved требует approved_at
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            text("UPDATE item_revision SET status = 'Approved' WHERE revision_id = :r"),
            {"r": rev},
        )
    session.execute(
        text(
            "UPDATE item_revision SET status = 'Approved', approved_by = :u, approved_at = now() WHERE revision_id = :r"
        ),
        {"r": rev, "u": world["user"]},
    )
    # возврат в разработку (REQ-LC-04)
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(
            text("UPDATE item_revision SET status = 'In_Development' WHERE revision_id = :r"),
            {"r": rev},
        )
    # утверждённые данные не правятся
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(
            text("UPDATE item_revision SET change_note = 'x' WHERE revision_id = :r"),
            {"r": rev},
        )
    # утверждённую ревизию не удалить
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(text("DELETE FROM item_revision WHERE revision_id = :r"), {"r": rev})
    session.execute(
        text("UPDATE item_revision SET status = 'Obsolete' WHERE revision_id = :r"), {"r": rev}
    )  # Approved → Obsolete ок
    session.execute(
        text("DELETE FROM item_revision WHERE revision_id = :r"), {"r": world["det_rev"]}
    )  # черновик удаляется (REQ-DM-07)


def test_assembly_is_allowed_under_schematic(session: Session, world: dict[str, int]) -> None:
    """Миграция 0006: сборка A допустима в составе электрики E; продукт — по-прежнему нет."""
    line = "INSERT INTO structure_line (parent_rev_id, child_id, quantity, source_system) VALUES (:p, :c, 1, 'ECAD')"
    session.execute(text(line), {"p": world["sch_rev"], "c": world["asm"]})  # A под E — ок
    with pytest.raises(IntegrityError, match="NESTING"), session.begin_nested():
        session.execute(text(line), {"p": world["sch_rev"], "c": world["prod"]})


def test_nesting_rules_and_children_guard(session: Session, world: dict[str, int]) -> None:
    line = "INSERT INTO structure_line (parent_rev_id, child_id, quantity, source_system) VALUES (:p, :c, 1, 'MANUAL')"
    session.execute(text(line), {"p": world["asm_rev"], "c": world["det"]})  # D под A — ок
    session.execute(  # компонент под A — ок
        text(
            "INSERT INTO structure_line (parent_rev_id, component_id, quantity, source_system) VALUES (:p, :c, 2, 'MCAD')"
        ),
        {"p": world["asm_rev"], "c": world["comp"]},
    )
    # продукт под сборкой
    with pytest.raises(IntegrityError, match="NESTING"), session.begin_nested():
        session.execute(text(line), {"p": world["asm_rev"], "c": world["prod"]})
    # у продукта нет состава
    with pytest.raises(IntegrityError, match="NESTING"), session.begin_nested():
        session.execute(text(line), {"p": world["prod_rev"], "c": world["det"]})
    # один потомок один раз на (ревизия, источник)
    with pytest.raises(IntegrityError, match="uq_sl_item"), session.begin_nested():
        session.execute(text(line), {"p": world["asm_rev"], "c": world["det"]})
    session.execute(  # утверждаем сборку — состав и файлы замораживаются
        text(
            "UPDATE item_revision SET status = 'Approved', approved_by = :u, approved_at = now() WHERE revision_id = :r"
        ),
        {"r": world["asm_rev"], "u": world["user"]},
    )
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(text(line), {"p": world["asm_rev"], "c": world["det"]})
    with pytest.raises(IntegrityError, match="IMMUTABLE"), session.begin_nested():
        session.execute(
            text("DELETE FROM structure_line WHERE parent_rev_id = :p"), {"p": world["asm_rev"]}
        )


def test_product_tables_accept_only_products(session: Session, world: dict[str, int]) -> None:
    with pytest.raises(IntegrityError, match="PRODUCT"), session.begin_nested():
        session.execute(
            text(
                "INSERT INTO product_line (product_id, child_id, quantity, valid_from, created_by) VALUES (:p, :c, 1, now(), :u)"
            ),
            {"p": world["asm"], "c": world["det"], "u": world["user"]},
        )
    session.execute(  # P → A: нормально
        text(
            "INSERT INTO product_line (product_id, child_id, quantity, valid_from, created_by) VALUES (:p, :c, 1, now(), :u)"
        ),
        {"p": world["prod"], "c": world["asm"], "u": world["user"]},
    )
