"""Каталог компонентов по MPN (REQ-ART-08, REQ-ART-09)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from hdms.api.v1.registry import COMMON_RESPONSES, Db, Engineer
from hdms.api.v1.schemas import (
    ComponentIn,
    ComponentOut,
    ComponentPatch,
    ComponentSearchOut,
    PageMeta,
    WhereUsedLineOut,
    WhereUsedOut,
)
from hdms.core.security import CurrentUser
from hdms.domain.registry.service import ComponentService

router = APIRouter(prefix="/components", tags=["components"])


@router.get("", operation_id="searchComponents", response_model=ComponentSearchOut)
def search_components(
    user: CurrentUser,
    db: Db,
    q: str | None = Query(default=None, max_length=100),
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ComponentSearchOut:
    rows, total = ComponentService(db, user).search(q, limit=limit, offset=offset)
    return ComponentSearchOut(
        meta=PageMeta(total=total, limit=limit, offset=offset),
        items=[ComponentOut.of(r) for r in rows],
    )


@router.post(
    "",
    operation_id="createComponent",
    response_model=ComponentOut,
    status_code=status.HTTP_201_CREATED,
    responses={**COMMON_RESPONSES, 409: {"description": "CONFLICT: MPN уже есть"}},
)
def create_component(body: ComponentIn, user: Engineer, db: Db) -> ComponentOut:
    svc = ComponentService(db, user)
    row = svc.create(
        body.mpn,
        body.description,
        manufacturer=body.manufacturer,
        uom=body.uom,
        analogs=body.analogs,
        attrs=body.attrs or None,
    )
    db.commit()
    return ComponentOut.of(row)


@router.get(
    "/{mpn}", operation_id="getComponent", response_model=ComponentOut, responses=COMMON_RESPONSES
)
def get_component(mpn: str, user: CurrentUser, db: Db) -> ComponentOut:
    return ComponentOut.of(ComponentService(db, user).get(mpn))


@router.patch(
    "/{mpn}",
    operation_id="updateComponent",
    response_model=ComponentOut,
    responses=COMMON_RESPONSES,
)
def update_component(mpn: str, body: ComponentPatch, user: Engineer, db: Db) -> ComponentOut:
    svc = ComponentService(db, user)
    row = svc.update(mpn, body.model_dump(exclude_unset=True))
    db.commit()
    return ComponentOut.of(row)


@router.get("/{mpn}/where-used", operation_id="componentWhereUsed", response_model=WhereUsedOut)
def component_where_used(mpn: str, user: CurrentUser, db: Db) -> WhereUsedOut:
    """Где используется компонент: позиции составов всех ревизий (цепочки вверх — в MVP-2 с BOM)."""
    svc = ComponentService(db, user)
    entries = svc.where_used(svc.get(mpn))
    return WhereUsedOut(lines=[WhereUsedLineOut.of(e) for e in entries], products=[], chains=[])
