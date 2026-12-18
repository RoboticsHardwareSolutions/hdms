"""ORM-модели всех таблиц Приложения A ТЗ (имена таблиц и колонок — как в ТЗ).

Ориентир по понятиям — Teamcenter: ``ItemMaster`` = Item (мастер-запись), ``ItemRevision`` = ItemRevision,
``StructureLine`` = BOM-line (позиция состава ревизии-родителя), ``ProductLine`` = позиция 150% BOM продукта.
Импортируется целиком в alembic ``env.py`` — metadata всегда соответствует базе (``alembic check``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.schema import Computed

from hdms.db.base import Base

ITEM_TYPES = ("P", "A", "D", "E", "B", "C", "G")
ROLES = ("reader", "engineer", "approver", "admin")
UOMS = ("шт", "м", "кг", "м2", "л")
SOURCES = ("MCAD", "ECAD", "PCB", "GENERIC", "MANUAL")  # ECAD — схема, PCB — плата

SKU_EXPR = (
    "project_code || item_type || '.' || group_code || '.' || LPAD(sequence_number::text, 5, '0')"
)


def _pk() -> Any:
    return mapped_column(BigInteger, Identity(), primary_key=True)


def _ts() -> Any:
    """TIMESTAMPTZ; default приложения — aware UTC (наивное datetime.now() сдвигало бы значения на пояс хоста)."""
    return mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=text("now()")
    )


# --- Пользователи, токены, роли ---------------------------------------------------------------


class AppUser(Base):
    __tablename__ = "app_user"

    user_id: Mapped[int] = _pk()
    login: Mapped[str] = mapped_column(String(64))
    full_name: Mapped[str] = mapped_column(String(255))
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    auth_source: Mapped[str] = mapped_column(
        String(8), default="ldap", server_default=text("'ldap'")
    )
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    __table_args__ = (UniqueConstraint("login", name="app_user_login_key"),)


class AuthToken(Base):
    __tablename__ = "auth_token"

    token_hash: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    kind: Mapped[str] = mapped_column(String(8))
    label: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[AppUser] = relationship()

    __table_args__ = (Index("ix_auth_token_user", "user_id"),)


class LdapGroupRole(Base):
    __tablename__ = "ldap_group_role"

    group_dn: Mapped[str] = mapped_column(Text, primary_key=True)
    role: Mapped[str] = mapped_column(String(16))
    updated_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


# --- Справочники и артикулы -------------------------------------------------------------------


class Project(Base):
    __tablename__ = "project"

    project_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    title: Mapped[str] = mapped_column(String(255))

    groups: Mapped[list[ItemGroup]] = relationship(back_populates="project")


class ItemGroup(Base):
    __tablename__ = "item_group"

    project_code: Mapped[str] = mapped_column(
        CHAR(2), ForeignKey("project.project_code"), primary_key=True
    )
    item_type: Mapped[str] = mapped_column(CHAR(1), primary_key=True)
    group_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    title: Mapped[str] = mapped_column(String(255))

    project: Mapped[Project] = relationship(back_populates="groups")


class ItemCounter(Base):
    __tablename__ = "item_counter"

    project_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    item_type: Mapped[str] = mapped_column(CHAR(1), primary_key=True)
    group_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    next_number: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_code", "item_type", "group_code"],
            ["item_group.project_code", "item_group.item_type", "item_group.group_code"],
        ),
    )


class ItemMaster(Base):
    """Мастер-запись изделия; ``display_sku`` генерирует СУБД (REQ-ART-01)."""

    __tablename__ = "item_master"

    item_id: Mapped[int] = _pk()
    project_code: Mapped[str] = mapped_column(CHAR(2))
    item_type: Mapped[str] = mapped_column(CHAR(1))
    group_code: Mapped[str] = mapped_column(CHAR(2))
    sequence_number: Mapped[int] = mapped_column(Integer)
    display_sku: Mapped[str] = mapped_column(String(12), Computed(SKU_EXPR, persisted=True))
    designation: Mapped[str | None] = mapped_column(String(32))  # обозначение ЕСКД (3111.10010.000)
    name: Mapped[str] = mapped_column(String(255))
    uom: Mapped[str] = mapped_column(String(4), default="шт", server_default=text("'шт'"))
    base_component: Mapped[int | None] = mapped_column(ForeignKey("component.component_id"))
    repo_url: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    created_at: Mapped[datetime] = _ts()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint(
            "project_code",
            "item_type",
            "group_code",
            "sequence_number",
            name="uq_item_master_number",
        ),
        UniqueConstraint("display_sku", name="item_master_display_sku_key"),
        Index(
            "ix_item_master_trgm",
            text("(display_sku || ' ' || name)"),
            postgresql_using="gin",
            postgresql_ops={"(display_sku || ' ' || name)": "gin_trgm_ops"},
        ),
        Index(
            "uq_item_master_designation",
            "designation",
            unique=True,
            postgresql_where=text("designation IS NOT NULL"),
        ),
        ForeignKeyConstraint(
            ["project_code", "item_type", "group_code"],
            ["item_group.project_code", "item_group.item_type", "item_group.group_code"],
        ),
    )

    revisions: Mapped[list[ItemRevision]] = relationship(back_populates="item")


# --- Каталог компонентов ------------------------------------------------------------------------


class Component(Base):
    __tablename__ = "component"

    component_id: Mapped[int] = _pk()
    mpn: Mapped[str] = mapped_column(String(100))  # нормализованный (strip, upper) — REQ-ART-09
    manufacturer: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(String(255))
    uom: Mapped[str] = mapped_column(String(4), default="шт", server_default=text("'шт'"))
    analogs: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    is_mechatronic: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    attrs: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        UniqueConstraint("mpn", name="component_mpn_key"),
        Index(
            "ix_component_trgm",
            text("(mpn || ' ' || description)"),
            postgresql_using="gin",
            postgresql_ops={"(mpn || ' ' || description)": "gin_trgm_ops"},
        ),
    )


# --- Ревизии и состав ----------------------------------------------------------------------------


class ItemRevision(Base):
    __tablename__ = "item_revision"

    revision_id: Mapped[int] = _pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    revision_code: Mapped[str] = mapped_column(CHAR(2))
    status: Mapped[str] = mapped_column(
        String(16), default="In_Development", server_default=text("'In_Development'")
    )
    change_note: Mapped[str | None] = mapped_column(Text)
    notice_number: Mapped[str | None] = mapped_column(String(20))
    created_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    created_at: Mapped[datetime] = _ts()
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_repo: Mapped[str | None] = mapped_column(Text)
    source_tag: Mapped[str | None] = mapped_column(String(64))
    source_commit: Mapped[str | None] = mapped_column(String(64))
    params: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )

    __table_args__ = (
        UniqueConstraint("item_id", "revision_code", name="uq_item_revision_code"),
        CheckConstraint("(status = 'In_Development') = (approved_at IS NULL)", name="chk_approval"),
        Index(
            "uq_one_draft",
            "item_id",
            unique=True,
            postgresql_where=text("status = 'In_Development'"),
        ),
        Index(
            "uq_rev_tag",
            "item_id",
            "source_tag",
            unique=True,
            postgresql_where=text("source_tag IS NOT NULL"),
        ),
        Index("ix_rev_resolve", "item_id", text("approved_at DESC")),
    )

    item: Mapped[ItemMaster] = relationship(back_populates="revisions")
    lines: Mapped[list[StructureLine]] = relationship(back_populates="parent_rev")
    files: Mapped[list[RevisionFile]] = relationship(back_populates="revision")


class RevisionFile(Base):
    __tablename__ = "revision_file"

    file_id: Mapped[int] = _pk()
    revision_id: Mapped[int] = mapped_column(
        ForeignKey("item_revision.revision_id", ondelete="CASCADE")
    )
    file_name: Mapped[str] = mapped_column(
        Text
    )  # относительный путь внутри релиза, например doc/pcb/x.pdf
    file_role: Mapped[str] = mapped_column(String(16))
    storage_key: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    uploaded_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("revision_id", "file_name", name="uq_revision_file_name"),)

    revision: Mapped[ItemRevision] = relationship(back_populates="files")


class StructureLine(Base):
    __tablename__ = "structure_line"

    line_id: Mapped[int] = _pk()
    parent_rev_id: Mapped[int] = mapped_column(
        ForeignKey("item_revision.revision_id", ondelete="CASCADE")
    )
    child_id: Mapped[int | None] = mapped_column(ForeignKey("item_master.item_id"))
    component_id: Mapped[int | None] = mapped_column(ForeignKey("component.component_id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    source_system: Mapped[str] = mapped_column(String(12))
    ref_des: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("num_nonnulls(child_id, component_id) = 1", name="chk_one_child"),
        Index(
            "uq_sl_item",
            "parent_rev_id",
            "child_id",
            "source_system",
            unique=True,
            postgresql_where=text("child_id IS NOT NULL"),
        ),
        Index(
            "uq_sl_comp",
            "parent_rev_id",
            "component_id",
            "source_system",
            unique=True,
            postgresql_where=text("component_id IS NOT NULL"),
        ),
    )

    parent_rev: Mapped[ItemRevision] = relationship(back_populates="lines")
    child: Mapped[ItemMaster | None] = relationship()
    component: Mapped[Component | None] = relationship()


# --- Продукт: 150% BOM, правила склейки, опции ------------------------------------------------------


class ProductLine(Base):
    __tablename__ = "product_line"

    line_id: Mapped[int] = _pk()
    product_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    child_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    selection_rule: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notice_number: Mapped[str | None] = mapped_column(String(20))
    eco_id: Mapped[int | None] = mapped_column(BigInteger)
    created_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="chk_interval"),
        Index("ix_pl_effective", "product_id", "valid_from", "valid_to"),
    )

    product: Mapped[ItemMaster] = relationship(foreign_keys=[product_id])
    child: Mapped[ItemMaster] = relationship(foreign_keys=[child_id])


class ProductMergeRule(Base):
    __tablename__ = "product_merge_rule"

    rule_id: Mapped[int] = _pk()
    product_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    component_id: Mapped[int] = mapped_column(ForeignKey("component.component_id"))
    rule: Mapped[str] = mapped_column(String(4))
    note: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="chk_merge_interval"),
        Index("ix_pmr_effective", "product_id", "component_id", "valid_from", "valid_to"),
    )


class OptionGroup(Base):
    __tablename__ = "option_group"

    group_id: Mapped[int] = _pk()
    product_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    code: Mapped[str] = mapped_column(String(40))
    mode: Mapped[str] = mapped_column(String(12))

    __table_args__ = (UniqueConstraint("product_id", "code", name="uq_option_group_code"),)


class ProductOption(Base):
    __tablename__ = "product_option"

    option_id: Mapped[int] = _pk()
    product_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(255))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("option_group.group_id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    __table_args__ = (UniqueConstraint("product_id", "code", name="uq_product_option_code"),)


class Configuration(Base):
    __tablename__ = "configuration"

    config_id: Mapped[int] = _pk()
    product_id: Mapped[int] = mapped_column(ForeignKey("item_master.item_id"))
    name: Mapped[str] = mapped_column(String(100))
    options: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    order_ref: Mapped[str | None] = mapped_column(String(50))
    created_by: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("product_id", "name", name="uq_configuration_name"),)


# --- Журнал -----------------------------------------------------------------------------------------


class AuditLog(Base):
    __tablename__ = "audit_log"

    event_id: Mapped[int] = _pk()
    at: Mapped[datetime] = _ts()
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    entity: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    entity_key: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint("num_nonnulls(entity_id, entity_key) = 1", name="chk_audit_target"),
        Index("ix_audit_entity", "entity", "entity_id"),
        Index("ix_audit_entity_key", "entity", "entity_key"),
    )
