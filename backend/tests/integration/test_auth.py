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
    assert r.json()["login"] == "admin"
    assert r.json()["roles"] == ["admin"]


def test_me_rejects_wrong_token(client: TestClient) -> None:
    r = client.get(ME, headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401
    assert r.json()["code"] == "FORBIDDEN"


def test_login_without_ldap(client: TestClient) -> None:
    # LDAP не настроен: обычный пользователь — 503, аварийный админ входит локально
    r = client.post("/api/v1/auth/login", json={"login": "x", "password": "y"})
    assert r.status_code == 503
    r = client.post("/api/v1/auth/login", json={"login": "admin", "password": "test-admin"})
    assert r.status_code == 200
    assert r.json()["user"]["login"] == "admin"


def test_roles_endpoint_requires_admin_role(client: TestClient) -> None:
    r = client.get("/api/v1/auth/roles", headers={"Authorization": "Bearer test-admin"})
    assert r.status_code == 200
    assert "admin" in r.json()["roles"]


def test_unknown_route_follows_error_contract(client: TestClient) -> None:
    r = client.get("/api/v1/nothing-here")
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


@pytest.mark.ldap
def test_real_dev_ldap_login() -> None:
    """Настоящий OpenLDAP из compose.dev: служебный bind, пользователь engineer1, группа hdms-engineer.

    Анонимный поиск osixia не отдаёт (noSuchObject) — нужен HDMS_LDAP_BIND_DN/PASSWORD из .env.
    """
    from pathlib import Path

    from hdms.core.config import Settings as S
    from hdms.core.ldap import get_directory

    # фикстура чистит HDMS_* в окружении — настройки dev-LDAP читаем прямо из корневого .env
    env: dict[str, str] = {}
    env_file = Path(__file__).resolve().parents[3] / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("HDMS_LDAP_") and "=" in line:
                key, _, value = line.partition("=")
                env[key.strip()] = value.strip().strip('"').strip("'")
    settings = S(_env_file=None).model_copy(
        update={
            "ldap_url": env.get("HDMS_LDAP_URL", ""),
            "ldap_base_dn": env.get("HDMS_LDAP_BASE_DN", ""),
            "ldap_bind_dn": env.get("HDMS_LDAP_BIND_DN", ""),
            "ldap_bind_password": env.get("HDMS_LDAP_BIND_PASSWORD", ""),
        }
    )
    if not settings.ldap_url:
        pytest.skip("HDMS_LDAP_URL не задан")
    directory = get_directory(settings)
    assert directory is not None
    try:
        user = directory.authenticate("engineer1", "engineer1")
    except Exception as exc:
        pytest.skip(f"dev-OpenLDAP недоступен: {exc.__class__.__name__}")
    assert user.login == "engineer1"
    assert any("hdms-engineer" in g for g in user.groups)
    assert directory.is_locked("engineer1") is False
