"""Журнал действий (REQ-NF-04, REQ-LC-09): все изменяющие операции пишутся в ``audit_log``."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from hdms.core.principal import Principal
from hdms.db.models import AuditLog


def write_audit(
    session: Session,
    user: Principal,
    entity: str,
    action: str,
    *,
    entity_id: int | None = None,
    entity_key: str | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditLog:
    """Одна запись журнала в текущей транзакции — фиксируется вместе с изменением."""
    entry = AuditLog(
        user_id=user.user_id,
        entity=entity,
        entity_id=entity_id,
        entity_key=entity_key,
        action=action,
        payload=payload,
    )
    session.add(entry)
    session.flush()
    return entry
