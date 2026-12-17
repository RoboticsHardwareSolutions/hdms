"""Схемы запросов/ответов API v1 (§10 ТЗ)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, Field, field_validator

from hdms.db.models import Component, ItemGroup, ItemMaster, Project
from hdms.domain.registry.service import WhereUsedEntry
from hdms.domain.registry.sku import cyrillic_chars

Code2 = Annotated[str, Field(min_length=2, max_length=2, examples=["GA"])]
Name = Annotated[str, Field(min_length=1, max_length=255)]
Uom = Annotated[str, Field(examples=["шт"])]


def _no_cyrillic(value: str) -> str:
    bad = cyrillic_chars(value)
    if bad:
        i, ch, lat = bad[0]
        raise ValueError(f"символ {i + 1} «{ch}» — кириллица, похожа на латинскую «{lat}»")
    return value.strip()


class ProjectIn(BaseModel):
    project_code: Code2
    title: Name

    _clean = field_validator("project_code")(_no_cyrillic)


class ProjectOut(BaseModel):
    project_code: str
    title: str

    @classmethod
    def of(cls, row: Project) -> ProjectOut:
        return cls(project_code=row.project_code, title=row.title)


class GroupIn(BaseModel):
    item_type: Annotated[str, Field(min_length=1, max_length=1, examples=["A"])]
    group_code: Code2
    title: Name

    _clean = field_validator("group_code")(_no_cyrillic)


class GroupOut(BaseModel):
    project_code: str
    item_type: str
    group_code: str
    title: str

    @classmethod
    def of(cls, row: ItemGroup) -> GroupOut:
        return cls(
            project_code=row.project_code,
            item_type=row.item_type,
            group_code=row.group_code,
            title=row.title,
        )


class BaseComponentRef(BaseModel):
    mpn: str
    description: str


class ItemIn(BaseModel):
    project: Code2
    type: Annotated[str, Field(min_length=1, max_length=1, examples=["D"])]
    group: Code2
    name: Name
    uom: Uom = "шт"
    sequence_number: int | None = Field(
        default=None, ge=0, le=99999, description="Только администратор (REQ-ART-04)"
    )
    base_component: str | None = Field(
        default=None, description="MPN исходного покупного изделия (REQ-ART-07)"
    )
    repo_url: str | None = None

    _clean = field_validator("project", "group")(_no_cyrillic)


class ItemPatch(BaseModel):
    name: Name | None = None
    uom: Uom | None = None
    base_component: str | None = None
    repo_url: str | None = None


class ItemOut(BaseModel):
    sku: str
    project: str
    type: str
    group: str
    sequence_number: int
    name: str
    uom: str
    base_component: BaseComponentRef | None
    repo_url: str | None
    created_at: datetime
    deleted_at: datetime | None

    @classmethod
    def of(cls, row: ItemMaster, base: Component | None = None) -> ItemOut:
        return cls(
            sku=f"{row.project_code}{row.item_type}.{row.group_code}.{row.sequence_number:05d}",
            project=row.project_code,
            type=row.item_type,
            group=row.group_code,
            sequence_number=row.sequence_number,
            name=row.name,
            uom=row.uom,
            base_component=BaseComponentRef(mpn=base.mpn, description=base.description)
            if base
            else None,
            repo_url=row.repo_url,
            created_at=row.created_at,
            deleted_at=row.deleted_at,
        )


class PageMeta(BaseModel):
    total: int
    limit: int
    offset: int


class ItemSearchOut(BaseModel):
    meta: PageMeta
    items: list[ItemOut]


class NextNumberOut(BaseModel):
    project: str
    type: str
    group: str
    sequence_number: int
    sku: str


class WhereUsedLineOut(BaseModel):
    line_id: int
    parent_sku: str
    parent_name: str
    parent_type: str
    revision_code: str
    revision_status: str
    quantity: Decimal
    source_system: str
    ref_des: list[str]

    @classmethod
    def of(cls, e: WhereUsedEntry) -> WhereUsedLineOut:
        return cls(**e.__dict__)


class ProductUsageOut(BaseModel):
    product_sku: str
    product_name: str
    quantity: Decimal
    selection_rule: str | None
    valid_from: datetime
    valid_to: datetime | None


class WhereUsedOut(BaseModel):
    lines: list[WhereUsedLineOut]
    products: list[ProductUsageOut]
    chains: list[list[str]]


class ComponentIn(BaseModel):
    mpn: Annotated[str, Field(min_length=1, max_length=100)]
    description: Name
    manufacturer: str | None = None
    uom: Uom = "шт"
    analogs: list[str] = Field(default_factory=list)
    attrs: dict[str, Any] = Field(default_factory=dict)


class ComponentPatch(BaseModel):
    description: Name | None = None
    manufacturer: str | None = None
    uom: Uom | None = None
    analogs: list[str] | None = None
    is_mechatronic: bool | None = None
    attrs: dict[str, Any] | None = None


class ComponentOut(BaseModel):
    mpn: str
    description: str
    manufacturer: str | None
    uom: str
    analogs: list[str]
    is_mechatronic: bool
    attrs: dict[str, Any]
    created_at: datetime

    @classmethod
    def of(cls, row: Component) -> ComponentOut:
        return cls(
            mpn=row.mpn,
            description=row.description,
            manufacturer=row.manufacturer,
            uom=row.uom,
            analogs=list(row.analogs),
            is_mechatronic=row.is_mechatronic,
            attrs=dict(row.attrs),
            created_at=row.created_at,
        )


class ComponentSearchOut(BaseModel):
    meta: PageMeta
    items: list[ComponentOut]
