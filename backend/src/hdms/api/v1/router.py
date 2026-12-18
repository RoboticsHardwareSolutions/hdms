"""Роутер ``/api/v1``.

Эндпоинты доменов (реестр, ревизии, импорт, продукт, BOM) добавляются в MVP-1/2.
"""

from __future__ import annotations

from fastapi import APIRouter

from hdms.api.v1 import admin, audit, auth, components, imports, registry, revisions

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(registry.router)
api_router.include_router(components.router)
api_router.include_router(revisions.router)
api_router.include_router(audit.router)
api_router.include_router(admin.router)
api_router.include_router(imports.router)
