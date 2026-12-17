"""REQ-NF-07: параллельная выдача номеров — разные номера, без пропусков и дублей."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from hdms.core.security import Principal
from hdms.db.models import AppUser
from hdms.db.session import make_test_engine
from hdms.domain.registry.service import RegistryService

pytestmark = pytest.mark.integration

PROJECT = "ZZ"  # отдельный проект, чтобы не мешать тестам в откатываемых транзакциях


@pytest.fixture
def committed_group(engine):  # type: ignore[no-untyped-def]
    """Справочники, зафиксированные в тестовой БД (потокам нужны видимые данные); чистим после."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM audit_log WHERE entity IN ('project','item_group','item_master') AND entity_key LIKE 'ZZ%'"
            )
        )
        conn.execute(
            text(
                "DELETE FROM structure_line WHERE child_id IN (SELECT item_id FROM item_master WHERE project_code = :p)"
            ),
            {"p": PROJECT},
        )
        conn.execute(text("SET session_replication_role = replica"))
        conn.execute(text("DELETE FROM item_master WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(text("SET session_replication_role = origin"))
        conn.execute(text("DELETE FROM item_counter WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(text("DELETE FROM item_group WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(text("DELETE FROM project WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(
            text("INSERT INTO project (project_code, title) VALUES (:p, 'Concurrency')"),
            {"p": PROJECT},
        )
        conn.execute(
            text(
                "INSERT INTO item_group (project_code, item_type, group_code, title) VALUES (:p, 'D', '32', 'Детали')"
            ),
            {"p": PROJECT},
        )
    yield
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM audit_log WHERE entity_key LIKE 'ZZ%'"))
        conn.execute(text("SET session_replication_role = replica"))
        conn.execute(text("DELETE FROM item_master WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(text("SET session_replication_role = origin"))
        conn.execute(text("DELETE FROM item_counter WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(text("DELETE FROM item_group WHERE project_code = :p"), {"p": PROJECT})
        conn.execute(text("DELETE FROM project WHERE project_code = :p"), {"p": PROJECT})


def test_parallel_issuance_gives_unique_contiguous_numbers(engine, committed_group) -> None:  # type: ignore[no-untyped-def]
    url = engine.url.render_as_string(hide_password=False)
    workers = 8

    with Session(make_test_engine(url)) as setup:  # пользователь заведён один раз, вне потоков
        user = RegistryService(setup, Principal(login="admin", roles=("admin",))).user_id
        setup.commit()

    def create_one(_: int) -> str:
        session = Session(make_test_engine(url))
        try:
            svc = RegistryService(session, Principal(login="admin", roles=("admin",), user_id=user))
            row = svc.create_item(project=PROJECT, item_type="D", group="32", name=f"Деталь {_}")
            session.commit()
            return f"{row.project_code}{row.item_type}.{row.group_code}.{row.sequence_number:05d}"
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        skus = list(pool.map(create_one, range(workers)))
    assert len(set(skus)) == workers, skus
    assert sorted(skus) == [f"ZZD.32.{i:05d}" for i in range(workers)]
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT next_number FROM item_counter WHERE project_code = :p"), {"p": PROJECT}
            ).scalar_one()
            == workers
        )


def test_app_user_row_is_created_for_stub_principal(session: Session) -> None:
    svc = RegistryService(session, Principal(login="ghost", roles=("engineer",)))
    uid = svc.user_id
    assert uid == svc.user_id  # одна запись на login
    assert session.get(AppUser, uid) is not None
