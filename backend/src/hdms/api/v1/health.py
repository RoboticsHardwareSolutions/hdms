"""Проверки живости и готовности — на корне, без авторизации: compose healthchecks и Caddy."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from hdms.api.deps import Settings, get_settings
from hdms.core.errors import error_response
from hdms.db.session import get_engine

log = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


def _engine(settings: Annotated[Settings, Depends(get_settings)]) -> Engine:
    return get_engine(settings)


@router.get("/healthz", operation_id="healthz", summary="Liveness")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", operation_id="readyz", summary="Readiness: база данных отвечает")
def readyz(engine: Annotated[Engine, Depends(_engine)]) -> Any:
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except SQLAlchemyError as exc:
        log.warning("readyz: база недоступна: %s", exc.__class__.__name__)
        return error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE, "UNAVAILABLE", "База данных недоступна"
        )
    return {"status": "ok", "database": "ok"}
