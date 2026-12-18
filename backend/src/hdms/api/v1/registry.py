"""Реестр: проекты, группы, артикулы (§10, REQ-ART-*), «где используется» (REQ-EXP-03)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from hdms.api.deps import Principal, get_db, require_roles
from hdms.api.v1.schemas import (
    GroupIn,
    GroupOut,
    ItemIn,
    ItemOut,
    ItemPatch,
    ItemSearchOut,
    NextNumberOut,
    PageMeta,
    ProductUsageOut,
    ProjectIn,
    ProjectOut,
    WhereUsedLineOut,
    WhereUsedOut,
)
from hdms.core.errors import AUTH_RESPONSES, ApiError
from hdms.core.security import CurrentUser
from hdms.db.models import Component, Project
from hdms.domain.registry.service import RegistryService

router = APIRouter(tags=["registry"])

Engineer = Annotated[Principal, Depends(require_roles("engineer", "admin"))]
Admin = Annotated[Principal, Depends(require_roles("admin"))]
Db = Annotated[Session, Depends(get_db)]

COMMON_RESPONSES = {**AUTH_RESPONSES, 422: {"description": "VALIDATION_ERROR"}}


def _base_component(db: Session, row_id: int | None) -> Component | None:
    return db.get(Component, row_id) if row_id is not None else None


# --- проекты и группы ----------------------------------------------------------------------------


@router.get("/projects", operation_id="listProjects", response_model=list[ProjectOut])
def list_projects(user: CurrentUser, db: Db) -> list[ProjectOut]:
    return [ProjectOut.of(p) for p in RegistryService(db, user).list_projects()]


@router.post(
    "/projects",
    operation_id="createProject",
    response_model=ProjectOut,
    status_code=status.HTTP_201_CREATED,
    responses=COMMON_RESPONSES,
)
def create_project(body: ProjectIn, user: Admin, db: Db) -> ProjectOut:
    svc = RegistryService(db, user)
    row = svc.create_project(body.project_code, body.title)
    db.commit()
    return ProjectOut.of(row)


@router.get(
    "/projects/{project_code}/groups", operation_id="listGroups", response_model=list[GroupOut]
)
def list_groups(
    project_code: str, user: CurrentUser, db: Db, type: str | None = Query(default=None)
) -> list[GroupOut]:
    if db.get(Project, project_code) is None:
        raise ApiError(404, "NOT_FOUND", f"Проект {project_code} не найден")
    return [GroupOut.of(g) for g in RegistryService(db, user).list_groups(project_code, type)]


@router.post(
    "/projects/{project_code}/groups",
    operation_id="createGroup",
    response_model=GroupOut,
    status_code=status.HTTP_201_CREATED,
    responses=COMMON_RESPONSES,
)
def create_group(project_code: str, body: GroupIn, user: Admin, db: Db) -> GroupOut:
    svc = RegistryService(db, user)
    row = svc.create_group(project_code, body.item_type, body.group_code, body.title)
    db.commit()
    return GroupOut.of(row)


# --- артикулы -------------------------------------------------------------------------------------


@router.get("/items", operation_id="searchItems", response_model=ItemSearchOut)
def search_items(
    user: CurrentUser,
    db: Db,
    q: str | None = Query(default=None, max_length=100),
    type: str | None = Query(default=None),
    project: str | None = Query(default=None),
    group: str | None = Query(default=None),
    include_deleted: bool = Query(default=False),
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ItemSearchOut:
    rows, total = RegistryService(db, user).search_items(
        q,
        item_type=type,
        project=project,
        group=group,
        include_deleted=include_deleted,
        limit=limit,
        offset=offset,
    )
    return ItemSearchOut(
        meta=PageMeta(total=total, limit=limit, offset=offset),
        items=[ItemOut.of(r, _base_component(db, r.base_component)) for r in rows],
    )


@router.get("/items/next-number", operation_id="nextNumber", response_model=NextNumberOut)
def next_number(
    user: CurrentUser,
    db: Db,
    project: str = Query(),
    type: str = Query(),
    group: str = Query(),
) -> NextNumberOut:
    """Предпросмотр следующего номера без резервирования (REQ-UI-02)."""
    seq = RegistryService(db, user).preview_next_number(project, type, group)
    return NextNumberOut(
        project=project,
        type=type,
        group=group,
        sequence_number=seq,
        sku=f"{project}{type}.{group}.{seq:05d}",
    )


@router.post(
    "/items",
    operation_id="createItem",
    response_model=ItemOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        **COMMON_RESPONSES,
        409: {"description": "CONFLICT: номер занят / группа исчерпана"},
    },
)
def create_item(body: ItemIn, user: Engineer, db: Db) -> ItemOut:
    if body.sequence_number is not None and "admin" not in user.roles:
        raise ApiError(403, "FORBIDDEN", "Номер вручную задаёт только администратор (REQ-ART-04)")
    svc = RegistryService(db, user)
    row = svc.create_item(
        project=body.project,
        item_type=body.type,
        group=body.group,
        name=body.name,
        uom=body.uom,
        sequence_number=body.sequence_number,
        base_component=body.base_component,
        repo_url=body.repo_url,
        designation=body.designation,
    )
    db.commit()
    return ItemOut.of(row, _base_component(db, row.base_component))


@router.get(
    "/items/{sku}", operation_id="getItem", response_model=ItemOut, responses=COMMON_RESPONSES
)
def get_item(
    sku: str, user: CurrentUser, db: Db, include_deleted: bool = Query(default=False)
) -> ItemOut:
    row = RegistryService(db, user).get_item(sku, include_deleted=include_deleted)
    return ItemOut.of(row, _base_component(db, row.base_component))


@router.patch(
    "/items/{sku}", operation_id="updateItem", response_model=ItemOut, responses=COMMON_RESPONSES
)
def update_item(sku: str, body: ItemPatch, user: Engineer, db: Db) -> ItemOut:
    svc = RegistryService(db, user)
    row = svc.update_item(sku, body.model_dump(exclude_unset=True))
    db.commit()
    return ItemOut.of(row, _base_component(db, row.base_component))


@router.delete(
    "/items/{sku}",
    operation_id="deleteItem",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**COMMON_RESPONSES, 409: {"description": "CONFLICT: используется"}},
)
def delete_item(sku: str, user: Engineer, db: Db) -> None:
    svc = RegistryService(db, user)
    svc.delete_item(sku)
    db.commit()


@router.get("/items/{sku}/where-used", operation_id="itemWhereUsed", response_model=WhereUsedOut)
def item_where_used(sku: str, user: CurrentUser, db: Db) -> WhereUsedOut:
    """Где используется (REQ-EXP-03): ревизии родителей, позиции продуктов, цепочки вверх до P."""
    svc = RegistryService(db, user)
    result = svc.where_used(svc.get_item(sku, include_deleted=True))
    return WhereUsedOut(
        lines=[WhereUsedLineOut.of(e) for e in result.entries],
        products=[ProductUsageOut(**p.__dict__) for p in result.products],
        chains=result.chains,
    )
