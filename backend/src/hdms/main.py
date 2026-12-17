"""Точка входа ASGI: ``uvicorn hdms.main:app``."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hdms import __version__
from hdms.api.v1 import api_router, health
from hdms.core.config import get_settings
from hdms.core.errors import register_exception_handlers
from hdms.core.logging import RequestIdMiddleware, configure_logging

log = logging.getLogger("hdms")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    log.info("HDMS %s стартует: %s", __version__, settings.public_dict())
    yield
    log.info("HDMS останавливается")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="HDMS API",
        version=__version__,
        description="Модуль управления электронной структурой изделия (ЭСИ / BOM). "
        "ТЗ — mclguide/REQ.md.",
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(RequestIdMiddleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(api_router)

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {"service": "hdms", "version": __version__, "docs": "/docs"}

    return app


app = create_app()
