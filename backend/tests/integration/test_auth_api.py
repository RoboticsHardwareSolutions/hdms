"""Аутентификация (REQ-ROLE-02, 03; REQ-NF-03): LDAP-вход, сеанс в cookie, токены скриптов, роли, блокировка."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer test-admin"}
BASE = "ou=groups,dc=hdms,dc=local"
MAPPING = {
    "entries": [
        {"group_dn": f"cn=hdms-reader,{BASE}", "role": "reader"},
        {"group_dn": f"cn=hdms-engineer,{BASE}", "role": "engineer"},
        {"group_dn": f"cn=hdms-approver,{BASE}", "role": "approver"},
        {"group_dn": f"cn=hdms-admin,{BASE}", "role": "admin"},
    ]
}


def _login(c: TestClient, login: str, password: str) -> object:
    return c.post("/api/v1/auth/login", json={"login": login, "password": password})


def test_ldap_login_sets_cookie_and_roles_from_groups(ldap_client: TestClient) -> None:
    assert (
        ldap_client.put("/api/v1/admin/ldap-roles", json=MAPPING, headers=AUTH).status_code == 200
    )
    r = _login(ldap_client, "engineer1", "engineer1")
    assert r.status_code == 200, r.text
    assert r.json()["user"] == {
        "login": "engineer1",
        "full_name": "Engineer One",
        "roles": ["engineer", "reader"],
        "auth_source": "ldap",
    }
    cookie = r.headers.get("set-cookie", "")
    assert "hdms_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    # сеанс работает без заголовка авторизации
    me = ldap_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["roles"] == ["engineer", "reader"]
    # инженер не админ
    assert ldap_client.put("/api/v1/admin/ldap-roles", json=MAPPING).status_code == 403
    # пользователь без групп — только читатель
    r = _login(ldap_client, "outsider", "outsider")
    assert r.json()["user"]["roles"] == ["reader"]
    # неверный пароль
    assert _login(ldap_client, "engineer1", "nope").status_code == 401


def test_logout_revokes_session(ldap_client: TestClient) -> None:
    _login(ldap_client, "reader1", "reader1")
    raw = ldap_client.cookies.get("hdms_session")
    assert ldap_client.post("/api/v1/auth/logout").status_code == 204
    assert ldap_client.get("/api/v1/auth/me").status_code == 401
    assert (
        ldap_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raw}"}).status_code
        == 401
    )  # отозван


def test_api_tokens_issue_list_revoke(ldap_client: TestClient) -> None:
    _login(ldap_client, "engineer1", "engineer1")
    r = ldap_client.post("/api/v1/auth/tokens", json={"label": "kompas"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["label"] == "kompas"
    assert body["token"]
    assert len(body["token"]) >= 32
    token = body["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    assert ldap_client.get("/api/v1/auth/me", headers=hdr).json()["login"] == "engineer1"
    listed = ldap_client.get("/api/v1/auth/tokens", headers=hdr).json()
    assert [t["token_id"] for t in listed] == [body["token_id"]]
    assert all(t["token"] is None for t in listed)
    # токен работает после выхода из сеанса; отзыв гасит его
    ldap_client.post("/api/v1/auth/logout")
    assert ldap_client.get("/api/v1/auth/me", headers=hdr).status_code == 200
    assert (
        ldap_client.delete(f"/api/v1/auth/tokens/{body['token_id']}", headers=hdr).status_code
        == 204
    )
    assert ldap_client.get("/api/v1/auth/me", headers=hdr).status_code == 401


def test_lock_in_ldap_revokes_tokens(ldap_client: TestClient, fake_directory) -> None:  # type: ignore[no-untyped-def]
    _login(ldap_client, "engineer1", "engineer1")
    token = ldap_client.post("/api/v1/auth/tokens", json={"label": "x"}).json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    assert ldap_client.get("/api/v1/auth/me", headers=hdr).status_code == 200
    fake_directory.locked.add("engineer1")
    r = ldap_client.get("/api/v1/auth/me", headers=hdr)
    assert r.status_code == 401
    assert "заблокирован" in r.json()["message"]
    fake_directory.locked.clear()
    assert ldap_client.get("/api/v1/auth/me", headers=hdr).status_code == 401  # токены уже отозваны


def test_role_mapping_validation_and_effect(ldap_client: TestClient) -> None:
    assert ldap_client.get("/api/v1/admin/ldap-roles", headers=AUTH).json() == {"entries": []}
    bad = {"entries": [{"group_dn": "cn=x", "role": "root"}]}
    assert ldap_client.put("/api/v1/admin/ldap-roles", json=bad, headers=AUTH).status_code == 422
    assert (
        ldap_client.put("/api/v1/admin/ldap-roles", json=MAPPING, headers=AUTH).status_code == 200
    )
    r = _login(ldap_client, "approver1", "approver1")
    assert r.json()["user"]["roles"] == ["approver", "reader"]
    r = _login(ldap_client, "admin1", "admin1")
    assert r.json()["user"]["roles"] == ["admin", "reader"]
    assert (
        ldap_client.post("/api/v1/projects", json={"project_code": "GB", "title": "B"}).status_code
        == 201
    )


def test_emergency_admin_login_and_roles(ldap_client: TestClient) -> None:
    r = _login(ldap_client, "admin", "test-admin")
    assert r.status_code == 200
    assert r.json()["user"]["auth_source"] == "local"
    assert r.json()["user"]["roles"] == ["admin"]
    token = ldap_client.post("/api/v1/auth/tokens", json={"label": "scripts"}).json()["token"]
    assert (
        ldap_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()[
            "login"
        ]
        == "admin"
    )
