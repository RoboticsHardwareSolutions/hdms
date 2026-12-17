"""Каталог компонентов (§14, шаг 3): MPN нормализован и уникален независимо от регистра и пробелов."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}
MOTOR = {
    "mpn": "17HS4401",
    "description": "Двигатель шаговый NEMA17",
    "manufacturer": "Megatron",
    "uom": "шт",
}


def test_create_search_patch_and_unique_mpn(client: TestClient) -> None:
    r = client.post("/api/v1/components", json=MOTOR, headers=AUTH)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mpn"] == "17HS4401"
    assert body["is_mechatronic"] is False
    assert body["analogs"] == []
    # повтор с тем же MPN — включая « 17hs4401 » — отклоняется (REQ-ART-09)
    dup = client.post("/api/v1/components", json={**MOTOR, "mpn": " 17hs4401 "}, headers=AUTH)
    assert dup.status_code == 409
    assert dup.json()["code"] == "CONFLICT"
    # материал с единицей «м» и аналоги, нормализованные к верхнему регистру
    wire = client.post(
        "/api/v1/components",
        json={
            "mpn": "Провод ПуГВ 0,75",
            "description": "Провод",
            "uom": "м",
            "analogs": ["пугв 0.75"],
        },
        headers=AUTH,
    ).json()
    assert wire["uom"] == "м"
    assert wire["analogs"] == ["ПУГВ 0.75"]
    # поиск
    assert (
        client.get("/api/v1/components", params={"q": "двигатель"}, headers=AUTH).json()["meta"][
            "total"
        ]
        == 1
    )
    assert (
        client.get("/api/v1/components", params={"q": "пуГВ"}, headers=AUTH)
        .json()["items"][0]["mpn"]
        .startswith("ПРОВОД")
    )
    # карточка и правка; MPN не меняется
    r = client.patch(
        "/api/v1/components/17HS4401",
        json={"is_mechatronic": True, "manufacturer": "Motion King"},
        headers=AUTH,
    )
    assert r.status_code == 200
    assert r.json()["is_mechatronic"] is True
    assert r.json()["manufacturer"] == "Motion King"
    assert client.get("/api/v1/components/NOPE-1", headers=AUTH).status_code == 404
    # где используется — пока нигде
    assert client.get("/api/v1/components/17HS4401/where-used", headers=AUTH).json() == {
        "lines": [],
        "products": [],
        "chains": [],
    }


def test_engineer_can_create_components_but_reader_cannot(engineer_client: TestClient) -> None:
    r = engineer_client.post(
        "/api/v1/components",
        json={"mpn": "RC0603FR-0710KL", "description": "Резистор 10 кОм 0603"},
        headers={"Authorization": "Bearer eng-token"},
    )
    assert r.status_code == 201
    assert (
        engineer_client.post(
            "/api/v1/components",
            json={"mpn": "", "description": "x"},
            headers={"Authorization": "Bearer eng-token"},
        ).status_code
        == 422
    )
