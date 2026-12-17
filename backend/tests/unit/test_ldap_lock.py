from __future__ import annotations

from hdms.core.ldap import _truthy


def test_ldap_attribute_lists_are_unwrapped() -> None:
    """ldap3 отдаёт атрибуты списками: ["FALSE"] — не заблокирован (ревью, №6)."""
    assert _truthy(["FALSE"]) is False
    assert _truthy(["false"]) is False
    assert _truthy(["0"]) is False
    assert _truthy([]) is False
    assert _truthy(None) is False
    assert _truthy(["20260101000000Z"]) is True
    assert _truthy(["TRUE"]) is True
    assert _truthy(True) is True
