from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

ME = "/api/v1/auth/me"


def test_me_without_token_is_401_forbidden(client: TestClient) -> None:
    r = client.get(ME)
    assert r.status_code == 401
    assert r.json() == {"code": "FORBIDDEN", "message": "Требуется аутентификация", "details": []}
    assert r.headers["www-authenticate"] == "Bearer"


def test_me_with_emergency_token(client: TestClient) -> None:
    r = client.get(ME, headers={"Authorization": "Bearer test-admin"})
    assert r.status_code == 200
    assert r.json() == {"login": "admin", "roles": ["admin"]}


def test_me_rejects_wrong_token(client: TestClient) -> None:
    r = client.get(ME, headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401
    assert r.json()["code"] == "FORBIDDEN"


def test_login_is_not_implemented_yet(client: TestClient) -> None:
    r = client.post("/api/v1/auth/login", json={"login": "x", "password": "y"})
    assert r.status_code == 501
    assert r.json()["code"] == "NOT_IMPLEMENTED"


def test_roles_endpoint_requires_admin_role(client: TestClient) -> None:
    r = client.get("/api/v1/auth/roles", headers={"Authorization": "Bearer test-admin"})
    assert r.status_code == 200
    assert "admin" in r.json()["roles"]


def test_unknown_route_follows_error_contract(client: TestClient) -> None:
    r = client.get("/api/v1/nothing-here")
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"
