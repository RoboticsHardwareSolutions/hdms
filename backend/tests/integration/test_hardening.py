"""Регрессии по находкам ревью (2026-12-18): время UTC, имена файлов, границы значений, журнал, пути."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from hdms.core.config import Settings
from hdms.core.ldap import FakeDirectory
from helpers import TEST_DB_URL, _make_client

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}


@pytest.fixture
def ga(client: TestClient) -> None:
    client.post("/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH)
    for t, g in (("D", "32"), ("A", "GF")):
        client.post(
            "/api/v1/projects/GA/groups",
            json={"item_type": t, "group_code": g, "title": g},
            headers=AUTH,
        )


def test_orm_timestamps_are_utc(client: TestClient, session: Session, ga: None) -> None:
    """Раньше default был наивный datetime.now() → в посе Europe/Moscow время уходило на 3 ч вперёд."""
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "t"},
        headers=AUTH,
    )
    stored = session.execute(
        text("SELECT created_at FROM item_master ORDER BY item_id DESC LIMIT 1")
    ).scalar_one()
    assert abs((stored - datetime.now(UTC)).total_seconds()) < 120
    audit = session.execute(
        text("SELECT at FROM audit_log ORDER BY event_id DESC LIMIT 1")
    ).scalar_one()
    assert abs((audit - datetime.now(UTC)).total_seconds()) < 120


def test_non_ascii_file_name_downloads(client: TestClient, ga: None) -> None:
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "x"},
        headers=AUTH,
    )
    client.post("/api/v1/items/GAA.GF.00000/revisions", json={}, headers=AUTH)
    r = client.post(
        "/api/v1/items/GAA.GF.00000/revisions/01/files",
        files={"file": ("Чертёж рамы.pdf", io.BytesIO(b"%PDF"), "application/pdf")},
        data={"file_role": "drawing", "file_name": "doc/Чертёж рамы.pdf"},
        headers=AUTH,
    )
    assert r.status_code == 201, r.text
    dl = client.get(
        f"/api/v1/items/GAA.GF.00000/revisions/01/files/{r.json()['file_id']}", headers=AUTH
    )
    assert dl.status_code == 200
    assert dl.content == b"%PDF"
    cd = dl.headers["content-disposition"]
    assert "filename*=UTF-8''" in cd
    assert "%D0%A7" in cd
    assert 'filename="' in cd  # ASCII-fallback для старых клиентов


def test_file_download_is_scoped_to_revision_path(client: TestClient, ga: None) -> None:
    for t, g in (("A", "GF"), ("A", "GF")):
        client.post(
            "/api/v1/items",
            json={"project": "GA", "type": t, "group": g, "name": "x"},
            headers=AUTH,
        )
    client.post("/api/v1/items/GAA.GF.00000/revisions", json={}, headers=AUTH)
    client.post("/api/v1/items/GAA.GF.00001/revisions", json={}, headers=AUTH)
    r = client.post(
        "/api/v1/items/GAA.GF.00000/revisions/01/files",
        files={"file": ("a.pdf", io.BytesIO(b"a"), "application/pdf")},
        data={"file_role": "drawing"},
        headers=AUTH,
    )
    fid = r.json()["file_id"]
    assert (
        client.get(f"/api/v1/items/GAA.GF.00000/revisions/01/files/{fid}", headers=AUTH).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/items/GAA.GF.00001/revisions/01/files/{fid}", headers=AUTH).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/items/GAA.GF.00000/revisions/99/files/{fid}", headers=AUTH).status_code
        == 404
    )


def test_patch_name_null_is_rejected(client: TestClient, ga: None) -> None:
    sku = client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "D", "group": "32", "name": "Деталь"},
        headers=AUTH,
    ).json()["sku"]
    r = client.patch(f"/api/v1/items/{sku}", json={"name": None}, headers=AUTH)
    assert r.status_code == 422
    assert client.get(f"/api/v1/items/{sku}", headers=AUTH).json()["name"] == "Деталь"


def test_oversized_values_are_422_not_500(client: TestClient, ga: None) -> None:
    r = client.post(
        "/api/v1/components",
        json={"mpn": "X", "description": "x", "manufacturer": "m" * 300},
        headers=AUTH,
    )
    assert r.status_code == 422
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "x"},
        headers=AUTH,
    )
    client.post("/api/v1/components", json={"mpn": "R-1", "description": "Резистор"}, headers=AUTH)
    client.post("/api/v1/items/GAA.GF.00000/revisions", json={}, headers=AUTH)
    r = client.put(
        "/api/v1/items/GAA.GF.00000/revisions/01/lines",
        json=[{"mpn": "R-1", "quantity": 1e10}],
        headers=AUTH,
    )
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_journal_keeps_delete_events(client: TestClient, ga: None) -> None:
    client.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "x"},
        headers=AUTH,
    )
    client.post("/api/v1/items/GAA.GF.00000/revisions", json={}, headers=AUTH)
    assert client.delete("/api/v1/items/GAA.GF.00000/revisions/01", headers=AUTH).status_code == 204
    audit = client.get("/api/v1/items/GAA.GF.00000/audit", headers=AUTH).json()
    deletes = [e for e in audit if e["action"] == "delete" and e["entity"] == "item_revision"]
    assert deletes
    assert deletes[0]["payload"]["revision"] == "01"
    assert (
        client.delete("/api/v1/items/gaa.gf.00000", headers=AUTH).status_code == 204
    )  # нижний регистр SKU
    audit = client.get("/api/v1/items/GAA.GF.00000/audit", headers=AUTH).json()
    assert any(
        e["action"] == "delete"
        and e["entity"] == "item_master"
        and e["entity_key"] == "GAA.GF.00000"
        for e in audit
    )


def test_upload_limit_returns_413(
    session: Session, fake_directory: FakeDirectory, ga_metadata: None
) -> None:
    settings = Settings(
        env="test",
        database_url=TEST_DB_URL or "postgresql+psycopg://invalid/invalid",
        token_pepper="test-pepper",
        emergency_admin_login="admin",
        emergency_admin_password="test-admin",
        emergency_admin_roles=("admin",),
        storage_backend="local",
        storage_local_root="/tmp/hdms-test-files-limit",
        max_upload_mb=1,
        _env_file=None,
    )
    c = _make_client(settings, session, fake_directory)
    c.post("/api/v1/projects", json={"project_code": "GA", "title": "GA"}, headers=AUTH)
    c.post(
        "/api/v1/projects/GA/groups",
        json={"item_type": "A", "group_code": "GF", "title": "g"},
        headers=AUTH,
    )
    c.post(
        "/api/v1/items",
        json={"project": "GA", "type": "A", "group": "GF", "name": "x"},
        headers=AUTH,
    )
    c.post("/api/v1/items/GAA.GF.00000/revisions", json={}, headers=AUTH)
    r = c.post(
        "/api/v1/items/GAA.GF.00000/revisions/01/files",
        files={
            "file": ("big.bin", io.BytesIO(b"0" * (2 * 1024 * 1024)), "application/octet-stream")
        },
        data={"file_role": "other"},
        headers=AUTH,
    )
    assert r.status_code == 413, r.text
    assert r.json()["code"] == "VALIDATION_ERROR"


@pytest.fixture
def ga_metadata() -> None:
    return None
