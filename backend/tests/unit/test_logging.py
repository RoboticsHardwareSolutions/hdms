from __future__ import annotations

import contextlib
import io
import json
import logging

from hdms.core.config import Settings
from hdms.core.logging import JsonFormatter, RequestIdFilter, _request_id_var, configure_logging


def _capture(settings: Settings, message: str) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(
        buf
    ):  # handler привязывается к sys.stdout в момент configure_logging
        configure_logging(settings)
        logging.getLogger("hdms.api.v1.test").warning(message)
    return buf.getvalue()


def test_request_id_reaches_records_of_child_loggers() -> None:
    """Фильтр стоит на handler: раньше request_id ставился только записям корневого логгера (ревью, №3)."""
    token = _request_id_var.set("req-42")
    try:
        out = _capture(Settings(env="test", token_pepper="p", _env_file=None), "проверка")
    finally:
        _request_id_var.reset(token)
    assert "req-42" in out


def test_json_formatter_emits_request_id_and_level() -> None:
    record = logging.LogRecord("hdms.x", logging.ERROR, __file__, 1, "boom %s", ("x",), None)
    record.request_id = "abc"  # type: ignore[attr-defined]
    payload = json.loads(JsonFormatter().format(record))
    assert payload["level"] == "ERROR"
    assert payload["message"] == "boom x"
    assert payload["request_id"] == "abc"


def test_request_id_filter_adds_field() -> None:
    record = logging.LogRecord("hdms", logging.INFO, __file__, 1, "m", (), None)
    token = _request_id_var.set("id-1")
    try:
        assert RequestIdFilter().filter(record) is True
        assert record.request_id == "id-1"  # type: ignore[attr-defined]
    finally:
        _request_id_var.reset(token)
