from __future__ import annotations

import pytest
from pydantic import ValidationError

from hdms.core.config import SECRET_FIELDS, Settings


def test_defaults_match_spec() -> None:
    s = Settings(env="local", _env_file=None)
    assert s.max_upload_mb == 500  # REQ-NF-02
    assert s.storage_backend == "local"
    assert s.emergency_admin_roles == ("admin",)
    assert s.ui_timezone == "Europe/Moscow"


def test_prod_requires_strong_secrets() -> None:
    with pytest.raises(ValidationError, match="TOKEN_PEPPER"):
        Settings(env="prod", token_pepper="short", emergency_admin_password="x", _env_file=None)
    with pytest.raises(ValidationError, match="EMERGENCY_ADMIN_PASSWORD"):
        Settings(env="prod", token_pepper="x" * 32, emergency_admin_password="", _env_file=None)


def test_public_dict_masks_secrets() -> None:
    s = Settings(
        env="local",
        token_pepper="pepper-value",
        emergency_admin_password="admin-value",
        s3_secret_key="s3-value",
        _env_file=None,
    )
    data = s.public_dict()
    for key in SECRET_FIELDS:
        if data.get(key):
            assert data[key] == "***"
    assert data["env"] == "local"


def test_csv_env_fields_are_not_json() -> None:
    # значения из .env — через запятую, не JSON (pydantic-settings по умолчанию ждёт JSON для list/tuple)
    import os

    os.environ["HDMS_EMERGENCY_ADMIN_ROLES"] = "admin, engineer"
    os.environ["HDMS_CORS_ORIGINS"] = "http://a, http://b"
    try:
        s = Settings(env="local", _env_file=None)
    finally:
        del os.environ["HDMS_EMERGENCY_ADMIN_ROLES"], os.environ["HDMS_CORS_ORIGINS"]
    assert s.emergency_admin_roles == ("admin", "engineer")
    assert s.cors_origins == ["http://a", "http://b"]


def test_empty_optional_path_from_env_is_none() -> None:
    import os

    os.environ["HDMS_LDAP_CA_CERT"] = ""
    try:
        assert Settings(env="local", _env_file=None).ldap_ca_cert is None
    finally:
        del os.environ["HDMS_LDAP_CA_CERT"]
