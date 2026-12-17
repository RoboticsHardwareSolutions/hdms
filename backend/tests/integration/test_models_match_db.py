"""ORM-метаданные совпадают с базой после миграций (= ``alembic check`` без trgm-индексов)."""

from __future__ import annotations

from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Index

import hdms.db.models  # noqa: F401
from hdms.db.base import Base

pytestmark = pytest.mark.integration


def _include_object(obj: Any, name: Any, type_: Any, reflected: Any, compare_to: Any) -> bool:
    is_trgm = (
        type_ == "index" and isinstance(obj, Index) and obj.name and str(obj.name).endswith("_trgm")
    )
    return not is_trgm


def test_models_match_database(engine) -> None:  # type: ignore[no-untyped-def]
    with engine.connect() as conn:
        mc = MigrationContext.configure(
            conn, opts={"compare_type": True, "include_object": _include_object}
        )
        diff = compare_metadata(mc, Base.metadata)
    assert diff == [], diff
