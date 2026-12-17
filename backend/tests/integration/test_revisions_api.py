"""Ревизии, состав, файлы, утверждение (§6, REQ-LC-01…09, REQ-DM-05, REQ-NF-02) — сценарий §14, шаги 5–6."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}
ENG = {"Authorization": "Bearer eng-token"}
PDF = b"%PDF-1.4 demo"  # 13 байт


@pytest.fixture
def world(client: TestClient) -> dict[str, str]:
    assert (
        client.post(
            "/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH
        ).status_code
        == 201
    )
    for t, g in (("D", "32"), ("A", "GF")):
        client.post(
            "/api/v1/projects/GA/groups",
            json={"item_type": t, "group_code": g, "title": g},
            headers=AUTH,
        )
    client.post(
        "/api/v1/components",
        json={"mpn": "17HS4401", "description": "Двигатель NEMA17"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/components",
        json={"mpn": "Провод ПуГВ 0,75", "description": "Провод", "uom": "м"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "Кронштейн"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "Рама"},
        headers=AUTH,
    )
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "Привод"},
        headers=AUTH,
    )
    return {"det": "GAD.32.00000", "asm": "GAA.GF.00000", "asm2": "GAA.GF.00001"}


def _upload(
    client: TestClient, sku: str, rev: str, name: str, content: bytes, role: str = "drawing"
) -> object:
    return client.post(
        f"/api/v1/items/{sku}/revisions/{rev}/files",
        files={"file": (name, io.BytesIO(content), "application/octet-stream")},
        data={"file_role": role, "file_name": name},
        headers=AUTH,
    )


def _approve_detail_with_file(client: TestClient, det: str) -> None:
    client.post(f"/api/v1/items/{det}/revisions", json={}, headers=AUTH)
    _upload(client, det, "01", "doc/d.pdf", b"d")
    r = client.post(
        f"/api/v1/items/{det}/revisions/01/approve", json={"comment": "ok"}, headers=AUTH
    )
    assert r.status_code == 200, r.text


def test_revision_lifecycle_and_files(
    client: TestClient, engineer_client: TestClient, world: dict[str, str]
) -> None:
    asm = world["asm"]
    r = client.post(f"/api/v1/items/{asm}/revisions", json={}, headers=AUTH)
    assert r.status_code == 201
    assert r.json()["revision_code"] == "01"
    assert r.json()["status"] == "In_Development"
    assert (
        client.post(f"/api/v1/items/{asm}/revisions", json={}, headers=AUTH).status_code == 409
    )  # REQ-DM-01

    # деталь не может содержать сборку (REQ-ART-06): чистый 422 от триггера, сессия остаётся рабочей
    client.post(f"/api/v1/items/{world['det']}/revisions", json={}, headers=AUTH)
    r = client.put(
        f"/api/v1/items/{world['det']}/revisions/01/lines",
        json=[{"child_sku": asm, "quantity": 1}],
        headers=AUTH,
    )
    assert r.status_code == 422
    assert "NESTING" in r.json()["details"][0]

    # состав сборки: деталь ×4, мотор с RefDes, провод в метрах
    good = [
        {"child_sku": world["det"], "quantity": 4},
        {"mpn": "17HS4401", "quantity": 2, "ref_des": ["M1", "M2"]},
        {"mpn": "провод пуГВ 0,75", "quantity": 2.5},
    ]
    r = client.put(f"/api/v1/items/{asm}/revisions/01/lines", json=good, headers=AUTH)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body[0]["child_sku"] == world["det"]
    assert body[1]["mpn"] == "17HS4401"
    assert body[1]["ref_des"] == ["M1", "M2"]
    assert body[1]["uom"] == "шт"
    assert body[2]["uom"] == "м"  # единица берётся из потомка (REQ-DM-04)
    assert body[2]["quantity"] == 2.5
    bad_qty = client.put(
        f"/api/v1/items/{asm}/revisions/01/lines",
        json=[{"mpn": "17HS4401", "quantity": 0}],
        headers=AUTH,
    )
    assert bad_qty.status_code == 422
    unknown = client.put(
        f"/api/v1/items/{asm}/revisions/01/lines",
        json=[{"mpn": "NOPE", "quantity": 1}],
        headers=AUTH,
    )
    assert unknown.status_code == 404
    dup = [
        {"mpn": "17HS4401", "quantity": 1, "ref_des": ["R1"]},
        {"child_sku": world["det"], "quantity": 1, "ref_des": ["R1"]},
    ]
    assert (
        client.put(f"/api/v1/items/{asm}/revisions/01/lines", json=dup, headers=AUTH).status_code
        == 422
    )  # RefDes дважды

    # REQ-LC-08(а): без файлов утверждение отклоняется
    r = client.post(
        f"/api/v1/items/{asm}/revisions/01/approve", json={"comment": "пилот"}, headers=AUTH
    )
    assert r.status_code == 409
    assert r.json()["code"] == "CONFLICT"
    assert "(а)" in r.json()["details"][0]

    # файлы: загрузка, дубль имени, роль, скачивание, дедупликация по содержимому
    r = _upload(client, asm, "01", "doc/drawing.pdf", PDF)
    assert r.status_code == 201
    assert r.json()["file_role"] == "drawing"
    assert r.json()["size_bytes"] == len(PDF)
    assert _upload(client, asm, "01", "doc/drawing.pdf", b"other").status_code == 409
    assert _upload(client, asm, "01", "x.pdf", b"x", role="blob").status_code == 422
    first = r.json()
    dl = client.get(f"/api/v1/items/{asm}/revisions/01/files/{first['file_id']}", headers=AUTH)
    assert dl.status_code == 200
    assert dl.content == PDF
    assert "drawing.pdf" in dl.headers["content-disposition"]
    r = _upload(client, asm, "01", "doc/copy.pdf", PDF)
    assert r.json()["sha256"] == first["sha256"]  # то же содержимое — тот же объект в хранилище

    # утверждающий — только approver/admin; инженеру отказано
    r = engineer_client.post(
        f"/api/v1/items/{asm}/revisions/01/approve", json={"comment": "x"}, headers=ENG
    )
    assert r.status_code == 403, r.text
    r = client.post(
        f"/api/v1/items/{asm}/revisions/01/approve",
        json={"comment": "Пилот", "notice_number": "ECO-1"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "Approved"
    assert r.json()["notice_number"] == "ECO-1"

    # утверждённое неизменяемо (REQ-DM-02): состав, файлы, удаление
    r = client.put(f"/api/v1/items/{asm}/revisions/01/lines", json=[], headers=AUTH)
    assert r.status_code == 409
    assert r.json()["code"] == "IMMUTABLE"
    assert _upload(client, asm, "01", "y.pdf", b"y").status_code == 409
    assert client.delete(f"/api/v1/items/{asm}/revisions/01", headers=AUTH).status_code == 409

    # журнал изделия содержит переходы статуса (REQ-LC-09)
    audit = client.get(f"/api/v1/items/{asm}/audit", headers=AUTH).json()
    actions = [e["action"] for e in audit]
    assert "approve" in actions
    assert "upload" in actions
    assert "lines_replace" in actions
    assert all(e["at"] for e in audit)


def test_new_revision_copies_structure_and_requires_reason(
    client: TestClient, world: dict[str, str]
) -> None:
    asm = world["asm"]
    assert client.post(f"/api/v1/items/{asm}/revisions", json={}, headers=AUTH).status_code == 201
    r = client.put(
        f"/api/v1/items/{asm}/revisions/01/lines",
        json=[{"child_sku": world["det"], "quantity": 4}],
        headers=AUTH,
    )
    assert r.status_code == 200
    _upload(client, asm, "01", "doc/a.pdf", b"a")
    # REQ-LC-08(б): у потомка нет ни одной ревизии — утверждение отклоняется
    r = client.post(
        f"/api/v1/items/{asm}/revisions/01/approve", json={"comment": "ok"}, headers=AUTH
    )
    assert r.status_code == 409
    assert any("(б)" in d and world["det"] in d for d in r.json()["details"])
    _approve_detail_with_file(client, world["det"])
    assert (
        client.post(
            f"/api/v1/items/{asm}/revisions/01/approve", json={"comment": "ok"}, headers=AUTH
        ).status_code
        == 200
    )

    # REQ-LC-06: причина изменения обязательна, когда ревизии уже есть
    assert client.post(f"/api/v1/items/{asm}/revisions", json={}, headers=AUTH).status_code == 422
    r = client.post(
        f"/api/v1/items/{asm}/revisions",
        json={"change_note": "Уточнение чертежа (FFF)"},
        headers=AUTH,
    )
    assert r.status_code == 201
    assert r.json()["revision_code"] == "02"
    detail = client.get(f"/api/v1/items/{asm}/revisions/02", headers=AUTH).json()
    assert [ln["child_sku"] for ln in detail["lines"]] == [
        world["det"]
    ]  # REQ-LC-01: состав скопирован
    assert [f["file_name"] for f in detail["files"]] == ["doc/a.pdf"]

    # утверждение 02 → 01 становится Obsolete (REQ-LC-02)
    client.post(
        f"/api/v1/items/{asm}/revisions/02/approve", json={"comment": "release"}, headers=AUTH
    )
    revs = {
        r["revision_code"]: r["status"]
        for r in client.get(f"/api/v1/items/{asm}/revisions", headers=AUTH).json()
    }
    assert revs == {"01": "Obsolete", "02": "Approved"}

    # where-used детали: обе ревизии сборки
    wu = client.get(f"/api/v1/items/{world['det']}/where-used", headers=AUTH).json()
    assert sorted(ln["revision_code"] for ln in wu["lines"]) == ["01", "02"]
    assert wu["lines"][0]["quantity"] == 4
    assert wu["lines"][0]["parent_sku"] == asm
    # используемую деталь удалить нельзя (REQ-ART-05)
    assert client.delete(f"/api/v1/items/{world['det']}", headers=AUTH).status_code == 409


def test_cycle_is_rejected_and_draft_can_be_deleted(
    client: TestClient, world: dict[str, str]
) -> None:
    asm, asm2 = world["asm"], world["asm2"]
    for sku in (asm, asm2):
        client.post(f"/api/v1/items/{sku}/revisions", json={}, headers=AUTH)
    r = client.put(
        f"/api/v1/items/{asm}/revisions/01/lines",
        json=[{"child_sku": asm2, "quantity": 1}],
        headers=AUTH,
    )
    assert r.status_code == 200
    r = client.put(
        f"/api/v1/items/{asm2}/revisions/01/lines",
        json=[{"child_sku": asm, "quantity": 1}],
        headers=AUTH,
    )
    assert r.status_code == 409
    assert r.json()["code"] == "CONFLICT"
    assert "цикл" in r.json()["message"].lower()
    # черновик удаляется вместе с составом (REQ-DM-07)
    assert client.delete(f"/api/v1/items/{asm2}/revisions/01", headers=AUTH).status_code == 204
    assert client.get(f"/api/v1/items/{asm2}/revisions", headers=AUTH).json() == []
    assert client.delete(f"/api/v1/items/{asm2}/revisions/01", headers=AUTH).status_code == 404
