"""Единый контракт ошибок API (REQ-API-01): ``{"code", "message", "details[]"}``."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DataError, IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class ErrorResponse(BaseModel):
    code: str
    message: str
    details: list[str] = []


class ApiError(Exception):
    """Бизнес-ошибка с HTTP-статусом и машинно-читаемым кодом."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.headers = headers


def _status_code_map(status: int) -> str:
    return {
        401: "FORBIDDEN",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "VALIDATION_ERROR",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
        501: "NOT_IMPLEMENTED",
    }.get(status, f"HTTP_{status}")


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[str] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(code=code, message=message, details=details or []).model_dump()
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def _validation_details(exc: RequestValidationError) -> list[str]:
    details: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ()) if part != "body")
        details.append(f"{loc}: {err['msg']}" if loc else str(err["msg"]))
    return details


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(
            422, "VALIDATION_ERROR", "Ошибка валидации запроса", _validation_details(exc)
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error_response(
            exc.status_code,
            _status_code_map(exc.status_code),
            str(exc.detail),
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError) -> JSONResponse:
        # нарушения, пойманные СУБД: триггеры REQ-DM-02/REQ-ART-06 и уникальные ограничения
        message = str(exc.orig).split("\n", 1)[0].strip() or "Нарушение ограничения целостности"
        message = message.split("DETAIL:")[0].strip()
        if message.startswith("IMMUTABLE"):
            return error_response(409, "IMMUTABLE", message)
        if message.startswith(("NESTING", "PRODUCT")):
            return error_response(422, "VALIDATION_ERROR", message, [message])
        return error_response(409, "CONFLICT", message, [message])

    @app.exception_handler(DataError)
    async def _data_error(request: Request, exc: DataError) -> JSONResponse:
        # значение не влезло в колонку (длина, точность NUMERIC) — ошибка запроса, а не сервера
        message = (
            str(exc.orig).split("\n", 1)[0].strip() or "Значение выходит за пределы допустимого"
        )
        return error_response(422, "VALIDATION_ERROR", message, [message])

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Необработанная ошибка: %s %s", request.method, request.url.path)
        return error_response(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера")


#: Responses-документация для OpenAPI: подключается к эндпоинтам с авторизацией.
AUTH_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"description": "Требуется действительный токен", "model": ErrorResponse},
}
