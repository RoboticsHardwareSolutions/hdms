"""Схемы запросов/ответов API v1 (§10 ТЗ)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

from hdms.db.models import Component, ItemGroup, ItemMaster, ItemRevision, Project, RevisionFile
from hdms.domain.registry.service import WhereUsedEntry
from hdms.domain.registry.sku import cyrillic_chars
from hdms.domain.revisions.service import LineOut as LineOutDomain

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
    designation: str | None = Field(
        default=None,
        max_length=32,
        description=(
            "Обозначение ЕСКД изделия (3111.10010.000): необязательно, уникально в реестре; "
            "импорт находит изделие по нему (REQ-IMP-08, п. 1а)"
        ),
    )

    _clean = field_validator("project", "group")(_no_cyrillic)


class ItemPatch(BaseModel):
    name: Name | None = None
    uom: Uom | None = None
    base_component: str | None = None
    repo_url: str | None = None
    designation: str | None = Field(
        default=None, max_length=32, description="null — снять обозначение"
    )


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
    designation: str | None = Field(description="Обозначение ЕСКД в канонической форме")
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
            designation=row.designation,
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
    quantity: float  # NUMERIC(12,3) → число в JSON, не строка
    source_system: str
    ref_des: list[str]

    @classmethod
    def of(cls, e: WhereUsedEntry) -> WhereUsedLineOut:
        return cls(**e.__dict__)


class ProductUsageOut(BaseModel):
    product_sku: str
    product_name: str
    quantity: float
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
    manufacturer: Annotated[str | None, Field(max_length=255)] = None
    uom: Uom = "шт"
    analogs: list[str] = Field(default_factory=list)
    attrs: dict[str, Any] = Field(default_factory=dict)


class ComponentPatch(BaseModel):
    description: Name | None = None
    manufacturer: Annotated[str | None, Field(max_length=255)] = None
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


# --- ревизии, состав, файлы, журнал ------------------------------------------------------------


class RevisionIn(BaseModel):
    change_note: str | None = Field(
        default=None,
        description="Причина изменения — обязательна, если есть предыдущие ревизии (REQ-LC-06)",
    )
    notice_number: str | None = Field(default=None, max_length=20)


class RevisionOut(BaseModel):
    revision_code: str
    status: str
    change_note: str | None
    notice_number: str | None
    created_at: datetime
    created_by: int
    approved_at: datetime | None
    approved_by: int | None
    source_repo: str | None
    source_tag: str | None
    source_commit: str | None
    params: dict[str, Any]

    @classmethod
    def of(cls, r: ItemRevision) -> RevisionOut:
        return cls(
            revision_code=r.revision_code,
            status=r.status,
            change_note=r.change_note,
            notice_number=r.notice_number,
            created_at=r.created_at,
            created_by=r.created_by,
            approved_at=r.approved_at,
            approved_by=r.approved_by,
            source_repo=r.source_repo,
            source_tag=r.source_tag,
            source_commit=r.source_commit,
            params=dict(r.params),
        )


class LineIn(BaseModel):
    child_sku: str | None = None
    mpn: str | None = None
    quantity: Decimal = Field(default=Decimal(1), gt=0, le=Decimal("9999999999.999"))
    ref_des: list[str] = Field(default_factory=list)
    note: str | None = None


class LineOut(BaseModel):
    line_id: int
    source_system: str
    quantity: float
    uom: str
    ref_des: list[str]
    note: str | None
    child_sku: str | None
    child_name: str | None
    child_type: str | None
    mpn: str | None
    component_description: str | None

    @classmethod
    def of(cls, line: LineOutDomain) -> LineOut:
        return cls(**line.__dict__)


class FileOut(BaseModel):
    file_id: int
    file_name: str
    file_role: str
    sha256: str
    size_bytes: int
    uploaded_at: datetime

    @classmethod
    def of(cls, f: RevisionFile) -> FileOut:
        return cls(
            file_id=f.file_id,
            file_name=f.file_name,
            file_role=f.file_role,
            sha256=f.sha256,
            size_bytes=f.size_bytes,
            uploaded_at=f.uploaded_at,
        )


class RevisionDetailOut(BaseModel):
    revision: RevisionOut
    lines: list[LineOut]
    files: list[FileOut]


class ApproveIn(BaseModel):
    comment: str | None = None
    notice_number: str | None = Field(default=None, max_length=20)


class AuditOut(BaseModel):
    at: datetime
    user_id: int | None
    entity: str
    entity_id: int | None
    entity_key: str | None
    action: str
    payload: dict[str, Any] | None


# --- импорт составов (§8.1, §8.5) ----------------------------------------------------------------


class ImportLineIn(BaseModel):
    child_sku: str | None = None
    mpn: str | None = None
    description: str | None = None
    manufacturer: str | None = None
    quantity: Decimal = Field(default=Decimal(1), gt=0, le=Decimal("9999999999.999"))
    uom: str | None = None
    ref_des: list[str] = Field(default_factory=list)
    material_quantities: list[Decimal | None] = Field(default_factory=list)


class ParentImportIn(BaseModel):
    parent_sku: str = Field(min_length=1)
    lines: list[ImportLineIn] = Field(min_length=1)


class ImportRequest(BaseModel):
    source_system: Literal["MCAD", "ECAD", "PCB", "GENERIC"]
    tool: str | None = Field(default=None, max_length=100)
    source_file: str | None = Field(default=None, max_length=255)
    dry_run: bool = True
    assemblies: list[ParentImportIn] = Field(min_length=1)


class LineChangeOut(BaseModel):
    kind: str
    key: str
    before: str
    after: str


class ParentReportOut(BaseModel):
    parent_sku: str
    action: str
    changes: list[LineChangeOut]
    errors: list[str]
    warnings: list[str]


class ImportErrorOut(BaseModel):
    parent_sku: str | None
    message: str
    row: int | None = None


class NewComponentOut(BaseModel):
    mpn: str
    description: str


class ImportReportOut(BaseModel):
    dry_run: bool
    source_system: str
    source_file: str | None
    ok: bool
    parents: list[ParentReportOut]
    new_components: list[NewComponentOut]
    errors: list[ImportErrorOut]


# --- импорт с релиза (REQ-IMP-09) ------------------------------------------------------------


class ReleaseImportIn(BaseModel):
    parent_sku: str = Field(min_length=1)
    tag: str = Field(pattern=r"^v\.?\d+\.\d+\.\d+$", examples=["v0.1.2"])
    dry_run: bool = True


class ReleaseImportOut(BaseModel):
    report: ImportReportOut
    revision_code: str | None
    tag: str
    commit: str | None
    files: list[str]
    params: dict[str, Any] = Field(default_factory=dict)
