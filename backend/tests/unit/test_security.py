from __future__ import annotations

import pytest

from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.core.security import Principal, get_current_user, hash_token, require_roles

SETTINGS = Settings(
    env="local",
    token_pepper="pepper",
    emergency_admin_login="admin",
    emergency_admin_password="secret-token",
    emergency_admin_roles=("admin", "engineer"),
    _env_file=None,
)


def test_hash_token_is_deterministic_and_peppered() -> None:
    assert hash_token("abc", "pepper") == hash_token("abc", "pepper")
    assert hash_token("abc", "pepper") != hash_token("abc", "other")
    assert len(hash_token("abc", "pepper")) == 64


def test_emergency_token_is_accepted() -> None:
    user = get_current_user(SETTINGS, "Bearer secret-token")
    assert user == Principal(login="admin", roles=("admin", "engineer"))


@pytest.mark.parametrize("header", [None, "", "Bearer", "Basic abc", "Bearer wrong"])
def test_missing_or_wrong_token_is_rejected(header: str | None) -> None:
    with pytest.raises(ApiError) as exc:
        get_current_user(SETTINGS, header)
    assert exc.value.status_code == 401
    assert exc.value.code == "FORBIDDEN"
    assert exc.value.headers == {"WWW-Authenticate": "Bearer"}


def test_require_roles_checks_membership() -> None:
    checker = require_roles("approver")
    with pytest.raises(ApiError) as exc:
        checker(Principal(login="x", roles=("reader",)))
    assert exc.value.status_code == 403
    assert checker(Principal(login="x", roles=("approver",))).login == "x"
