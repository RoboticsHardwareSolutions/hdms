"""Администрирование: соответствие «группа LDAP → роль» (REQ-ROLE-03)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from hdms.api.deps import Principal, get_settings, require_roles
from hdms.api.v1.registry import Db
from hdms.core.config import Settings
from hdms.domain.auth.service import AuthService

router = APIRouter(prefix="/admin", tags=["admin"])

Admin = Annotated[Principal, Depends(require_roles("admin"))]


class LdapRoleEntry(BaseModel):
    group_dn: str = Field(min_length=1)
    role: str


class LdapRoleMappingOut(BaseModel):
    entries: list[LdapRoleEntry]


@router.get("/ldap-roles", operation_id="getLdapRoleMapping", response_model=LdapRoleMappingOut)
def get_mapping(
    user: Admin, db: Db, settings: Annotated[Settings, Depends(get_settings)]
) -> LdapRoleMappingOut:
    svc = AuthService(db, settings, None)
    return LdapRoleMappingOut(
        entries=[LdapRoleEntry(group_dn=e["group_dn"], role=e["role"]) for e in svc.role_mapping()]
    )


@router.put("/ldap-roles", operation_id="replaceLdapRoleMapping", response_model=LdapRoleMappingOut)
def replace_mapping(
    body: LdapRoleMappingOut,
    user: Admin,
    db: Db,
    settings: Annotated[Settings, Depends(get_settings)],
) -> LdapRoleMappingOut:
    """Заменяет всё соответствие целиком (REQ-ROLE-03)."""
    svc = AuthService(db, settings, None)
    svc.replace_role_mapping(user, [(e.group_dn, e.role) for e in body.entries])
    db.commit()
    return LdapRoleMappingOut(
        entries=[LdapRoleEntry(group_dn=e["group_dn"], role=e["role"]) for e in svc.role_mapping()]
    )
