from __future__ import annotations

import pytest

from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.core.principal import Principal, hash_token
from hdms.core.security import _bearer_token, require_roles
from hdms.domain.auth.service import AuthService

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


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Bearer secret-token", "secret-token"),
        ("bearer secret-token", "secret-token"),
        ("Bearer  spaced  ", "spaced"),
        ("Bearer", None),
        ("", None),
        (None, None),
        ("Basic abc", None),
    ],
)
def test_bearer_parsing(header: str | None, expected: str | None) -> None:
    assert _bearer_token(header) == expected


def test_emergency_password_is_accepted_without_db() -> None:
    user = AuthService(None, SETTINGS, None).authenticate("secret-token")  # type: ignore[arg-type]
    assert user.login == "admin"
    assert user.roles == ("admin", "engineer")
    assert user.auth_source == "local"
    assert user.user_id is None


def test_require_roles_checks_membership() -> None:
    checker = require_roles("approver")
    with pytest.raises(ApiError) as exc:
        checker(Principal(login="x", roles=("reader",)))
    assert exc.value.status_code == 403
    assert checker(Principal(login="x", roles=("approver",))).login == "x"
