"""Аутентификация и токены (REQ-ROLE-02, 03; REQ-NF-03): вход по LDAP, сеанс UI, токены скриптов.

Токены непрозрачные, хранятся хешами (``auth_token``): ``session`` — httpOnly cookie со сроком,
``api`` — токен скрипта без срока. Роли пересчитываются при каждом входе по ``ldap_group_role``;
``app_user.roles`` — кэш. При обращении с токеном проверяется блокировка в LDAP (кэш 60 с).
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from hdms.core.audit import write_audit
from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.core.ldap import LdapDirectory, LdapUser
from hdms.core.principal import Principal, hash_token
from hdms.db.models import AppUser, AuthToken, LdapGroupRole

ROLES = ("reader", "engineer", "approver", "admin")
TOKEN_ID_LENGTH = 12  # префикс хеша, под которым токен виден владельцу


@dataclass(frozen=True)
class IssuedToken:
    token_id: str
    token: str  # показывается один раз
    label: str | None
    created_at: datetime
    expires_at: datetime | None


def token_id_of(token_hash: str) -> str:
    return token_hash[:TOKEN_ID_LENGTH]


class AuthService:
    def __init__(
        self, session: Session, settings: Settings, directory: LdapDirectory | None
    ) -> None:
        self.session = session
        self.settings = settings
        self.directory = directory
        self._pepper = settings.token_pepper

    # --- вход ------------------------------------------------------------------------------------
    def login(self, login: str, password: str) -> tuple[Principal, IssuedToken]:
        """LDAP-пользователь → app_user (upsert) → токен; аварийный админ — из настроек."""
        login = login.strip()
        if not login or not password:
            raise ApiError(422, "VALIDATION_ERROR", "Нужны логин и пароль")
        same_login = hmac.compare_digest(
            login.encode(), self.settings.emergency_admin_login.encode()
        )
        same_password = hmac.compare_digest(
            password.encode(), self.settings.emergency_admin_password.encode()
        )
        if self.settings.emergency_admin_password and same_login and same_password:
            user = self._ensure_local_admin()
            principal = Principal(
                login=user.login,
                roles=tuple(user.roles),
                user_id=user.user_id,
                full_name=user.full_name,
                auth_source="local",
            )
        else:
            if self.directory is None:
                raise ApiError(503, "UNAVAILABLE", "LDAP не настроен (HDMS_LDAP_URL)")
            ldap_user: LdapUser = self.directory.authenticate(login, password)
            roles = self.roles_for_groups(ldap_user.groups)
            user = self._upsert_ldap_user(ldap_user, roles)
            principal = Principal(
                login=user.login,
                roles=tuple(user.roles),
                user_id=user.user_id,
                full_name=user.full_name,
                auth_source="ldap",
            )
        if not user.is_active:
            raise ApiError(403, "FORBIDDEN", "Учётная запись отключена")
        issued = self._issue(
            user, kind="session", label="ui", ttl=self.settings.session_ttl_hours * 3600
        )
        write_audit(
            self.session,
            principal,
            "app_user",
            "login",
            entity_id=user.user_id,
            payload={"login": user.login},
        )
        return principal, issued

    def logout(self, raw_token: str | None) -> None:
        if raw_token:
            self.session.execute(
                update(AuthToken)
                .where(AuthToken.token_hash == self._hash(raw_token), AuthToken.kind == "session")
                .values(revoked_at=datetime.now(UTC))
            )

    # --- проверка токена -------------------------------------------------------------------------
    def authenticate(self, raw_token: str, *, touch: bool = True) -> Principal:
        """Токен (cookie или Bearer) → Principal. Аварийный пароль из настроек тоже принимается."""
        if self.settings.emergency_admin_password and hmac.compare_digest(
            self._hash(raw_token), self._hash(self.settings.emergency_admin_password)
        ):
            return Principal(
                login=self.settings.emergency_admin_login,
                roles=tuple(self.settings.emergency_admin_roles),
                full_name="Аварийный администратор",
                auth_source="local",
            )
        row = self.session.execute(
            select(AuthToken).where(AuthToken.token_hash == self._hash(raw_token))
        ).scalar_one_or_none()
        if row is None or row.revoked_at is not None:
            raise ApiError(401, "FORBIDDEN", "Недействительный токен")
        now = datetime.now(UTC)
        if row.expires_at is not None and row.expires_at <= now:
            raise ApiError(
                401,
                "FORBIDDEN",
                "Срок действия токена истёк",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = self.session.get(AppUser, row.user_id)
        if user is None or not user.is_active:
            raise ApiError(401, "FORBIDDEN", "Учётная запись отключена")
        if (
            user.auth_source == "ldap"
            and self.directory is not None
            and self.directory.is_locked(user.login)
        ):
            # REQ-NF-03: блокировка в LDAP гасит токены не позднее 60 с
            self.session.execute(
                update(AuthToken).where(AuthToken.user_id == user.user_id).values(revoked_at=now)
            )
            self.session.commit()  # отзыв должен пережить отказ
            raise ApiError(401, "FORBIDDEN", "Учётная запись заблокирована в LDAP")
        if touch and (row.last_used_at is None or (now - row.last_used_at) > timedelta(seconds=60)):
            row.last_used_at = now
            self.session.commit()  # читаемые эндпоинты не коммитят — фиксируем отметку здесь
        return Principal(
            login=user.login,
            roles=tuple(user.roles),
            user_id=user.user_id,
            full_name=user.full_name,
            auth_source=user.auth_source,
        )

    # --- персональные токены (REQ-ROLE-02) -------------------------------------------------------
    def issue_api_token(self, principal: Principal, label: str | None) -> IssuedToken:
        user = self._require_db_user(principal)
        issued = self._issue(user, kind="api", label=label, ttl=None)
        write_audit(
            self.session,
            principal,
            "auth_token",
            "issue",
            entity_id=user.user_id,
            payload={"label": label, "token_id": issued.token_id},
        )
        return issued

    def list_tokens(self, principal: Principal) -> list[dict[str, Any]]:
        user = self._require_db_user(principal)
        rows = self.session.scalars(
            select(AuthToken)
            .where(
                AuthToken.user_id == user.user_id,
                AuthToken.kind == "api",
                AuthToken.revoked_at.is_(None),
            )
            .order_by(AuthToken.created_at)
        ).all()
        return [
            {
                "token_id": token_id_of(r.token_hash),
                "label": r.label,
                "created_at": r.created_at,
                "expires_at": r.expires_at,
                "last_used_at": r.last_used_at,
            }
            for r in rows
        ]

    def revoke_token(self, principal: Principal, token_id: str) -> None:
        user = self._require_db_user(principal)
        rows = self.session.scalars(
            select(AuthToken).where(
                AuthToken.user_id == user.user_id,
                AuthToken.kind == "api",
                AuthToken.revoked_at.is_(None),
            )
        ).all()
        target = [r for r in rows if token_id_of(r.token_hash) == token_id]
        if not target:
            raise ApiError(404, "NOT_FOUND", f"Токен {token_id} не найден")
        target[0].revoked_at = datetime.now(UTC)
        self.session.flush()
        write_audit(
            self.session,
            principal,
            "auth_token",
            "revoke",
            entity_id=user.user_id,
            payload={"token_id": token_id},
        )

    # --- роли LDAP → роль системы (REQ-ROLE-03) --------------------------------------------------
    def roles_for_groups(self, group_dns: tuple[str, ...] | list[str]) -> list[str]:
        mapping = self.session.scalars(select(LdapGroupRole)).all()
        roles = {m.role for m in mapping if m.group_dn in group_dns}
        roles.add("reader")  # любой аутентифицированный пользователь — читатель
        return sorted(r for r in roles if r in ROLES)

    def role_mapping(self) -> list[dict[str, str]]:
        rows = self.session.scalars(select(LdapGroupRole).order_by(LdapGroupRole.group_dn)).all()
        return [
            {"group_dn": r.group_dn, "role": r.role, "updated_at": r.updated_at.isoformat()}
            for r in rows
        ]

    def replace_role_mapping(
        self, principal: Principal, entries: list[tuple[str, str]]
    ) -> list[dict[str, str]]:
        seen: set[str] = set()
        for dn, role in entries:
            if not dn.strip():
                raise ApiError(422, "VALIDATION_ERROR", "Пустой DN группы")
            if role not in ROLES:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    f"Неизвестная роль {role!r}",
                    [f"допустимо: {', '.join(ROLES)}"],
                )
            if dn in seen:
                raise ApiError(422, "VALIDATION_ERROR", f"Группа {dn} повторяется")
            seen.add(dn)
        user_id = self._audit_user_id(principal)
        self.session.execute(delete(LdapGroupRole))
        for dn, role in entries:
            self.session.add(LdapGroupRole(group_dn=dn.strip(), role=role, updated_by=user_id))
        self.session.flush()
        write_audit(
            self.session,
            principal,
            "ldap_group_role",
            "replace",
            entity_key="*",
            payload={"entries": len(entries)},
        )
        return self.role_mapping()

    # --- внутреннее ------------------------------------------------------------------------------
    def _hash(self, raw: str) -> str:
        return hash_token(raw, self._pepper)

    def _issue(
        self, user: AppUser, *, kind: str, label: str | None, ttl: int | None
    ) -> IssuedToken:
        raw = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        row = AuthToken(
            token_hash=self._hash(raw),
            user_id=user.user_id,
            kind=kind,
            label=label,
            created_at=now,
            expires_at=(now + timedelta(seconds=ttl)) if ttl else None,
        )
        self.session.add(row)
        self.session.flush()
        return IssuedToken(
            token_id=token_id_of(row.token_hash),
            token=raw,
            label=label,
            created_at=now,
            expires_at=row.expires_at,
        )

    def _audit_user_id(self, principal: Principal) -> int:
        """Кто менял: пользователь из БД; для аварийного админа запись заводится по login."""
        if (
            principal.user_id is not None
            and self.session.get(AppUser, principal.user_id) is not None
        ):
            return principal.user_id
        user = self.session.execute(
            select(AppUser).where(AppUser.login == principal.login)
        ).scalar_one_or_none()
        if user is None:
            user = AppUser(
                login=principal.login,
                full_name=principal.full_name or principal.login,
                roles=list(principal.roles),
                auth_source="local",
            )
            self.session.add(user)
            self.session.flush()
        return user.user_id

    def _require_db_user(self, principal: Principal) -> AppUser:
        if principal.user_id is None:
            raise ApiError(
                409,
                "CONFLICT",
                "Аварийный админ без персональных токенов: войдите через /auth/login",
            )
        user = self.session.get(AppUser, principal.user_id)
        if user is None:
            raise ApiError(404, "NOT_FOUND", "Пользователь не найден")
        return user

    def _upsert_ldap_user(self, ldap_user: LdapUser, roles: list[str]) -> AppUser:
        user = self.session.execute(
            select(AppUser).where(AppUser.login == ldap_user.login)
        ).scalar_one_or_none()
        if user is None:
            user = AppUser(
                login=ldap_user.login,
                full_name=ldap_user.full_name,
                roles=roles,
                auth_source="ldap",
            )
            self.session.add(user)
        else:
            user.full_name = ldap_user.full_name
            user.roles = roles  # кэш ролей из групп
            user.auth_source = "ldap"
        self.session.flush()
        return user

    def _ensure_local_admin(self) -> AppUser:
        login = self.settings.emergency_admin_login
        user = self.session.execute(
            select(AppUser).where(AppUser.login == login)
        ).scalar_one_or_none()
        if user is None:
            user = AppUser(
                login=login,
                full_name="Аварийный администратор",
                roles=list(self.settings.emergency_admin_roles),
                auth_source="local",
            )
            self.session.add(user)
            self.session.flush()
        else:
            user.roles = list(self.settings.emergency_admin_roles)
            user.auth_source = "local"
        return user


__all__ = ["AuthService", "IssuedToken", "token_id_of"]
