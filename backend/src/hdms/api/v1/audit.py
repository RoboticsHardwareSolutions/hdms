"""Журнал изделия (REQ-NF-04, REQ-UI-01)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hdms.api.deps import get_settings
from hdms.api.v1.registry import Db
from hdms.api.v1.schemas import AuditOut
from hdms.core.config import Settings
from hdms.core.security import CurrentUser
from hdms.domain.revisions.service import RevisionService

router = APIRouter(prefix="/items/{sku}/audit", tags=["audit"])


@router.get("", operation_id="itemAudit", response_model=list[AuditOut])
def item_audit(
    sku: str, user: CurrentUser, db: Db, settings: Annotated[Settings, Depends(get_settings)]
) -> list[AuditOut]:
    svc = RevisionService(db, user, settings)
    item = svc.registry.get_item(sku, include_deleted=True)
    return [AuditOut(**e) for e in svc.audit_for_item(item)]
