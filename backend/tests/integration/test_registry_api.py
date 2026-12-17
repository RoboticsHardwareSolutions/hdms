"""Реестр через API: справочники, генератор артикулов (§14, шаги 1–4), карточка, аудит."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}


def _setup_ga(client: TestClient) -> None:
    assert (
        client.post(
            "/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH
        ).status_code
        == 201
    )
    for t, g, title in (("D", "32", "Детали"), ("A", "GF", "Сборки"), ("P", "A1", "Продукты")):
        r = client.post(
            "/api/v1/projects/GA/groups",
            json={"item_type": t, "group_code": g, "title": title},
            headers=AUTH,
        )
        assert r.status_code == 201, r.text


def test_projects_and_groups_require_admin_and_are_unique(
    client: TestClient, engineer_client: TestClient
) -> None:
    eng = {"Authorization": "Bearer eng-token"}
    assert (
        engineer_client.post(
            "/api/v1/projects", json={"project_code": "GA", "title": "x"}, headers=eng
        ).status_code
        == 403
    )
    _setup_ga(client)
    assert (
        client.post(
            "/api/v1/projects", json={"project_code": "GA", "title": "dup"}, headers=AUTH
        ).status_code
        == 409
    )
    r = client.get("/api/v1/projects", headers=AUTH)
    assert r.status_code == 200
    assert [p["project_code"] for p in r.json()] == ["GA"]
    r = client.get("/api/v1/projects/GA/groups?type=D", headers=AUTH)
    assert [g["group_code"] for g in r.json()] == ["32"]
    assert client.get("/api/v1/projects/ZZ/groups", headers=AUTH).status_code == 404
    bad = client.post("/api/v1/projects", json={"project_code": "GА", "title": "x"}, headers=AUTH)
    assert bad.status_code == 422
    assert "кириллица" in bad.text


def test_generator_scenario_from_acceptance(client: TestClient, session: Session) -> None:
    """§14, шаг 2: 00000 и 00001; вручную 00004; далее 00002, 00003, 00005."""
    _setup_ga(client)

    def create(seq: int | None = None) -> str:
        body = {"project": "GA", "type": "D", "group": "32", "name": "Деталь", "uom": "шт"}
        if seq is not None:
            body["sequence_number"] = seq
        r = client.post("/api/v1/items", json=body, headers=AUTH)
        assert r.status_code == 201, r.text
        return r.json()["sku"]

    assert create() == "GAD.32.00000"
    assert create() == "GAD.32.00001"
    assert create(4) == "GAD.32.00004"
    assert create() == "GAD.32.00002"
    assert create() == "GAD.32.00003"
    assert create() == "GAD.32.00005"
    # занятый номер — CONFLICT, счётчик не сдвинулся
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "x", "sequence_number": 4},
        headers=AUTH,
    )
    assert r.status_code == 409
    assert r.json()["code"] == "CONFLICT"
    # предпросмотр без резервирования
    r = client.get(
        "/api/v1/items/next-number",
        params={"project": "GA", "type": "D", "group": "32"},
        headers=AUTH,
    )
    assert r.json() == {
        "project": "GA",
        "type": "D",
        "group": "32",
        "sequence_number": 6,
        "sku": "GAD.32.00006",
    }
    # журнал: ручной номер помечен
    rows = session.execute(
        text(
            "SELECT entity_key, payload FROM audit_log WHERE entity = 'item_master' AND action = 'create' ORDER BY event_id"
        )
    ).all()
    assert rows[2][0] == "GAD.32.00004"
    assert rows[2][1]["номер задан вручную"] is True
    assert rows[0][1]["номер задан вручную"] is False


def test_manual_number_requires_admin(
    engineer_client: TestClient, client: TestClient, session: Session
) -> None:
    _setup_ga(client)
    r = engineer_client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "x", "sequence_number": 7},
        headers={"Authorization": "Bearer eng-token"},
    )
    assert r.status_code == 403
    r = engineer_client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "x"},
        headers={"Authorization": "Bearer eng-token"},
    )
    assert r.status_code == 201
    assert r.json()["sku"] == "GAD.32.00000"


def test_item_card_search_patch_and_cyrillic_rejection(client: TestClient) -> None:
    _setup_ga(client)
    r = client.post(
        "/api/v1/items",
        json={
            "project": "GA",
            "type": "D",
            "group": "32",
            "name": "Кронштейн двигателя",
            "uom": "шт",
        },
        headers=AUTH,
    )
    sku = r.json()["sku"]
    assert (
        client.get(f"/api/v1/items/{sku.lower()}", headers=AUTH).json()["name"]
        == "Кронштейн двигателя"
    )
    bad = client.get("/api/v1/items/GAС.BN.00007", headers=AUTH)
    assert bad.status_code == 422
    assert "кириллица" in bad.text
    # поиск по имени и фильтрам
    r = client.get("/api/v1/items", params={"q": "кроншт"}, headers=AUTH).json()
    assert r["meta"]["total"] == 1
    assert r["items"][0]["sku"] == sku
    assert (
        client.get("/api/v1/items", params={"type": "A"}, headers=AUTH).json()["meta"]["total"] == 0
    )
    # карточка: менять можно всё, кроме составляющих артикула
    r = client.patch(
        f"/api/v1/items/{sku}",
        json={"name": "Кронштейн (новый)", "repo_url": "https://github.com/x/y"},
        headers=AUTH,
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Кронштейн (новый)"
    assert r.json()["repo_url"] == "https://github.com/x/y"
    r = client.patch(f"/api/v1/items/{sku}", json={"name": "   "}, headers=AUTH)
    assert r.status_code == 422
    # создание в несуществующей группе / с плохой единицей
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "ZZ", "name": "x"},
        headers=AUTH,
    )
    assert r.status_code == 404
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "x", "uom": "л1"},
        headers=AUTH,
    )
    assert r.status_code == 422


def test_logical_delete(client: TestClient) -> None:
    _setup_ga(client)
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "x"},
        headers=AUTH,
    )
    sku = r.json()["sku"]
    assert client.delete(f"/api/v1/items/{sku}", headers=AUTH).status_code == 204
    assert client.get(f"/api/v1/items/{sku}", headers=AUTH).status_code == 404
    assert client.get(
        f"/api/v1/items/{sku}", params={"include_deleted": True}, headers=AUTH
    ).json()["deleted_at"]
    # номер занят навсегда: следующий — не переиспользует
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "y"},
        headers=AUTH,
    )
    assert r.json()["sequence_number"] == 1


def test_where_used_is_empty_for_new_item(client: TestClient) -> None:
    _setup_ga(client)
    r = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "x"},
        headers=AUTH,
    ).json()
    wu = client.get(f"/api/v1/items/{r['sku']}/where-used", headers=AUTH).json()
    assert wu == {"lines": [], "products": [], "chains": []}
