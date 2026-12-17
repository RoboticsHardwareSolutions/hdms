"""OpenLDAP (REQ-ROLE-03, REQ-NF-03): пароль пользователя, его группы, признак блокировки.

Интерфейс :class:`LdapDirectory` изолирует ``ldap3`` (pure Python):
реализация :class:`Ldap3Directory`
и тестовый двойник :class:`FakeDirectory`. Группы ищутся по ``member=<dn>``: при bootstrap через
``slapadd`` атрибут ``memberOf`` у пользователей не заполняется (см. deploy/openldap/README.md).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

from fastapi import Depends

from hdms.core.config import Settings, get_settings
from hdms.core.errors import ApiError

log = logging.getLogger(__name__)

LOCK_TTL_SECONDS = 60  # REQ-NF-03: блокировка в LDAP действует не позднее минуты
#: атрибуты, по которым распознаётся заблокированная учётная запись (ppolicy / nsAccountLock)
LOCK_ATTRIBUTES = ("pwdAccountLockedTime", "nsAccountLock", "accountLockedTime")


@dataclass(frozen=True)
class LdapUser:
    dn: str
    login: str
    full_name: str
    groups: tuple[str, ...]  # DN групп


class LdapDirectory(Protocol):
    def authenticate(self, login: str, password: str) -> LdapUser: ...
    def is_locked(self, login: str) -> bool: ...


def _truthy(value: object) -> bool:
    """ldap3 возвращает атрибуты списками: ["FALSE"] — не заблокирован, ["2026…"] — заблокирован."""
    if isinstance(value, list):
        value = value[0] if len(value) == 1 else value
    return bool(value) and str(value).strip().upper() not in ("FALSE", "0", "[]")


class Ldap3Directory:
    """Каталог через ldap3: служебный bind → поиск DN пользователя → bind пользователя → группы."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._server: Any = None
        self._lock_cache: dict[str, tuple[float, bool]] = {}

    def _ldap_server(self) -> Any:
        import ldap3

        if self._server is None:
            tls = None
            if self.settings.ldap_use_starttls or self.settings.ldap_url.startswith("ldaps"):
                tls = ldap3.Tls(
                    validate=ldap3.CERT_REQUIRED,
                    ca_certs_file=str(self.settings.ldap_ca_cert)
                    if self.settings.ldap_ca_cert
                    else None,
                )
            self._server = ldap3.Server(
                self.settings.ldap_url, use_ssl=self.settings.ldap_url.startswith("ldaps"), tls=tls
            )
        return self._server

    def _connect(
        self, user: str | None = None, password: str | None = None, *, must_bind: bool = True
    ) -> Any:
        import ldap3

        conn = ldap3.Connection(
            self._ldap_server(),
            user=user or self.settings.ldap_bind_dn or None,
            password=password if user else self.settings.ldap_bind_password or None,
            auto_bind=True,
            raise_exceptions=must_bind,
        )
        if self.settings.ldap_use_starttls and not conn.tls_started:
            conn.start_tls()
        return conn

    def authenticate(self, login: str, password: str) -> LdapUser:
        import ldap3
        from ldap3.utils.conv import escape_filter_chars

        conn = self._connect()
        try:
            conn.search(
                self.settings.ldap_base_dn,
                f"(&(objectClass=inetOrgPerson)(uid={escape_filter_chars(login)}))",
                attributes=("cn",),
            )
            if not conn.entries:
                raise ApiError(401, "FORBIDDEN", "Неверный логин или пароль")
            entry = conn.entries[0]
            user_dn, full_name = entry.entry_dn, str(entry.cn.value or login)
            user_conn = ldap3.Connection(
                self._ldap_server(),
                user=user_dn,
                password=password,
                auto_bind=False,
                raise_exceptions=False,
            )
            try:
                if not user_conn.bind():
                    raise ApiError(401, "FORBIDDEN", "Неверный логин или пароль")
            finally:
                user_conn.unbind()
            conn.search(
                self.settings.ldap_base_dn,
                f"(&(objectClass=groupOfNames)(member={escape_filter_chars(user_dn)}))",
                attributes=("cn",),
            )
            groups = tuple(sorted(e.entry_dn for e in conn.entries))
            return LdapUser(dn=user_dn, login=login, full_name=full_name, groups=groups)
        finally:
            conn.unbind()

    def is_locked(self, login: str) -> bool:
        """Пользователь заблокирован (ppolicy / nsAccountLock) или исчез из каталога."""
        from ldap3.utils.conv import escape_filter_chars

        now = time.monotonic()
        cached = self._lock_cache.get(login)
        if cached and now - cached[0] < LOCK_TTL_SECONDS:
            return cached[1]
        conn = self._connect()
        try:
            # только атрибуты из схемы каталога: неизвестного имени slapd не прощает
            schema_attrs = {
                a.lower()
                for a in (conn.server.schema.attribute_types if conn.server.schema else {})
            }
            attrs = [a for a in LOCK_ATTRIBUTES if a.lower() in schema_attrs] or None
            conn.search(
                self.settings.ldap_base_dn,
                f"(&(objectClass=inetOrgPerson)(uid={escape_filter_chars(login)}))",
                attributes=attrs,
            )
            if not conn.entries:
                locked = True
            else:
                attrs = conn.entries[0].entry_attributes_as_dict
                locked = any(_truthy(attrs.get(a)) for a in LOCK_ATTRIBUTES)
        finally:
            conn.unbind()
        self._lock_cache[login] = (now, locked)
        return locked


class FakeDirectory:
    """Тестовый двойник: пользователи с паролями и группами; флаг блокировки."""

    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.locked: set[str] = set()

    def add(self, login: str, password: str, full_name: str, groups: tuple[str, ...] = ()) -> str:
        dn = f"uid={login},ou=users,dc=example,dc=org"
        self.users[login] = {
            "password": password,
            "dn": dn,
            "full_name": full_name,
            "groups": groups,
        }
        return dn

    def authenticate(self, login: str, password: str) -> LdapUser:
        u = self.users.get(login)
        if u is None or u["password"] != password:
            raise ApiError(401, "FORBIDDEN", "Неверный логин или пароль")
        return LdapUser(
            dn=u["dn"], login=login, full_name=u["full_name"], groups=tuple(u["groups"])
        )

    def is_locked(self, login: str) -> bool:
        return login in self.locked


_directories: dict[str, LdapDirectory] = {}


def get_directory(settings: Annotated[Settings, Depends(get_settings)]) -> LdapDirectory | None:
    """Один экземпляр на URL (кэш блокировки живёт в экземпляре); None — LDAP не настроен."""
    if not settings.ldap_url:
        return None
    key = f"{settings.ldap_url}|{settings.ldap_bind_dn}|{settings.ldap_use_starttls}"
    if key not in _directories:
        _directories[key] = Ldap3Directory(settings)
    return _directories[key]
