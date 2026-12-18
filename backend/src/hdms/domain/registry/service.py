"""Реестр: справочники проектов и групп, выдача артикулов, карточка изделия, «где используется».

Требования: REQ-ART-01…09, REQ-EXP-03, REQ-NF-06. Ориентир — Teamcenter (Item / ItemRevision,
Where Used). Все изменяющие методы пишут ``audit_log`` в той же транзакции.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from hdms.core.audit import write_audit
from hdms.core.errors import ApiError
from hdms.core.principal import Principal
from hdms.db.models import (
    UOMS,
    AppUser,
    Component,
    ItemGroup,
    ItemMaster,
    ItemRevision,
    ProductLine,
    Project,
    StructureLine,
)
from hdms.domain.registry.sku import (
    GROUP_RE,
    PROJECT_RE,
    SkuParts,
    validate_code,
    validate_item_type,
    validate_sku,
)

MAX_SEQUENCE = 99999


@dataclass(frozen=True)
class WhereUsedEntry:
    """Позиция состава, в которой изделие/компонент является потомком."""

    line_id: int
    parent_sku: str
    parent_name: str
    parent_type: str
    revision_code: str
    revision_status: str
    quantity: Decimal
    source_system: str
    ref_des: list[str]


@dataclass(frozen=True)
class ProductUsage:
    """Позиция 150% BOM продукта (§7.2)."""

    product_sku: str
    product_name: str
    quantity: Decimal
    selection_rule: str | None
    valid_from: datetime
    valid_to: datetime | None


@dataclass(frozen=True)
class WhereUsed:
    entries: list[WhereUsedEntry]
    products: list[ProductUsage]
    chains: list[list[str]]  # пути вверх до продуктов P: [артикул родителя, ..., артикул продукта]


def normalize_mpn(value: str) -> str:
    """REQ-ART-09: без пробелов по краям, в верхнем регистре."""
    return value.strip().upper()


def _sku_of(row: ItemMaster) -> str:
    return f"{row.project_code}{row.item_type}.{row.group_code}.{row.sequence_number:05d}"


class RegistryService:
    def __init__(self, session: Session, user: Principal) -> None:
        self.session = session
        self.user = user

    # --- текущий пользователь -------------------------------------------------------------------
    @property
    def user_id(self) -> int:
        """app_user для внешнего ключа created_by. auth — заглушка: запись заводится по login."""
        if self.user.user_id is not None:
            return self.user.user_id
        existing = self.session.execute(
            select(AppUser.user_id).where(AppUser.login == self.user.login)
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        # параллельные запросы могут заводить запись одновременно — upsert, затем читаем
        self.session.execute(
            pg_insert(AppUser)
            .values(
                login=self.user.login,
                full_name=self.user.login,
                roles=list(self.user.roles),
                auth_source="local",
            )
            .on_conflict_do_nothing(index_elements=["login"])
        )
        row_id = self.session.execute(
            select(AppUser.user_id).where(AppUser.login == self.user.login)
        ).scalar_one()
        return int(row_id)

    # --- справочники (REQ-ART-02) --------------------------------------------------------------
    def list_projects(self) -> Sequence[Project]:
        return self.session.scalars(select(Project).order_by(Project.project_code)).all()

    def create_project(self, code: str, title: str) -> Project:
        code = validate_code(code, "project", PROJECT_RE, "[A-Z]{2}")
        if self.session.get(Project, code) is not None:
            raise ApiError(409, "CONFLICT", f"Проект {code} уже существует")
        row = Project(project_code=code, title=title.strip())
        self.session.add(row)
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "project",
            "create",
            entity_key=code,
            payload={"title": row.title},
        )
        return row

    def list_groups(self, project_code: str, item_type: str | None = None) -> Sequence[ItemGroup]:
        stmt = select(ItemGroup).where(ItemGroup.project_code == project_code)
        if item_type:
            stmt = stmt.where(ItemGroup.item_type == validate_item_type(item_type))
        return self.session.scalars(stmt.order_by(ItemGroup.item_type, ItemGroup.group_code)).all()

    def create_group(
        self, project_code: str, item_type: str, group_code: str, title: str
    ) -> ItemGroup:
        item_type = validate_item_type(item_type)
        group_code = validate_code(group_code, "group", GROUP_RE, "[A-Z0-9]{2}")
        if self.session.get(Project, project_code) is None:
            raise ApiError(404, "NOT_FOUND", f"Проект {project_code} не найден")
        pk = (project_code, item_type, group_code)
        if self.session.get(ItemGroup, pk) is not None:
            raise ApiError(
                409, "CONFLICT", f"Группа {project_code}/{item_type}/{group_code} уже существует"
            )
        row = ItemGroup(
            project_code=project_code,
            item_type=item_type,
            group_code=group_code,
            title=title.strip(),
        )
        self.session.add(row)
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "item_group",
            "create",
            entity_key=f"{project_code}:{item_type}:{group_code}",
            payload={"title": row.title},
        )
        return row

    def _group(self, parts: SkuParts | tuple[str, str, str]) -> ItemGroup:
        p, t, g = (
            (parts.project, parts.item_type, parts.group) if isinstance(parts, SkuParts) else parts
        )
        row = self.session.get(ItemGroup, (p, t, g))
        if row is None:
            raise ApiError(
                404,
                "NOT_FOUND",
                f"Группа {p}/{t}/{g} не найдена",
                ["создайте группу в справочнике"],
            )
        return row

    # --- счётчик номеров (REQ-ART-03, REQ-ART-04) ----------------------------------------------
    def _smallest_free(self, project: str, item_type: str, group: str, start: int) -> int | None:
        return self.session.execute(
            text(
                "SELECT min(n) FROM generate_series(:start, :max) AS n "
                "WHERE NOT EXISTS (SELECT 1 FROM item_master m WHERE m.project_code = :p "
                "AND m.item_type = :t AND m.group_code = :g AND m.sequence_number = n)"
            ),
            {"start": start, "max": MAX_SEQUENCE, "p": project, "t": item_type, "g": group},
        ).scalar()

    def preview_next_number(self, project: str, item_type: str, group: str) -> int:
        """Предпросмотр без резервирования: наименьший свободный номер от счётчика (REQ-UI-02)."""
        self._group((project, item_type, group))
        current = self.session.execute(
            text(
                "SELECT next_number FROM item_counter WHERE project_code = :p "
                "AND item_type = :t AND group_code = :g"
            ),
            {"p": project, "t": item_type, "g": group},
        ).scalar()
        seq = self._smallest_free(project, item_type, group, current or 0)
        if seq is None:
            raise ApiError(409, "CONFLICT", "Группа исчерпана: свободных номеров нет")
        return seq

    def _lock_counter(self, project: str, item_type: str, group: str) -> int:
        """Блокирует строку счётчика до конца транзакции и возвращает next_number (REQ-ART-03)."""
        self.session.execute(
            text(
                "INSERT INTO item_counter (project_code, item_type, group_code) "
                "VALUES (:p, :t, :g) ON CONFLICT DO NOTHING"
            ),
            {"p": project, "t": item_type, "g": group},
        )
        value = self.session.execute(
            text(
                "SELECT next_number FROM item_counter WHERE project_code = :p AND item_type = :t "
                "AND group_code = :g FOR UPDATE"
            ),
            {"p": project, "t": item_type, "g": group},
        ).scalar_one()
        return int(value)

    def _issue_sequence(
        self, project: str, item_type: str, group: str, explicit: int | None
    ) -> tuple[int, bool]:
        """(номер, задан вручную): генератор — наименьший свободный, ручной счётчик не сдвигает."""
        current = self._lock_counter(project, item_type, group)
        if explicit is None:
            seq = self._smallest_free(project, item_type, group, current)
            if seq is None:
                raise ApiError(409, "CONFLICT", "Группа исчерпана: свободных номеров нет")
            self.session.execute(
                text(
                    "UPDATE item_counter SET next_number = :next WHERE project_code = :p "
                    "AND item_type = :t AND group_code = :g"
                ),
                {"next": seq + 1, "p": project, "t": item_type, "g": group},
            )
            return seq, False
        if not 0 <= explicit <= MAX_SEQUENCE:
            raise ApiError(422, "VALIDATION_ERROR", f"Номер {explicit} вне диапазона 00000…99999")
        if self._smallest_free(project, item_type, group, explicit) != explicit:
            raise ApiError(
                409,
                "CONFLICT",
                f"Номер {explicit:05d} в группе {project}/{item_type}/{group} занят",
            )
        return explicit, True

    # --- изделия --------------------------------------------------------------------------------
    def create_item(
        self,
        *,
        project: str,
        item_type: str,
        group: str,
        name: str,
        uom: str = "шт",
        sequence_number: int | None = None,
        base_component: str | None = None,
        repo_url: str | None = None,
        designation: str | None = None,
    ) -> ItemMaster:
        project = validate_code(project, "project", PROJECT_RE, "[A-Z]{2}")
        item_type = validate_item_type(item_type)
        group = validate_code(group, "group", GROUP_RE, "[A-Z0-9]{2}")
        self._group((project, item_type, group))
        if not name.strip():
            raise ApiError(422, "VALIDATION_ERROR", "Наименование обязательно")
        if uom not in UOMS:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Единица измерения {uom!r} неизвестна",
                [f"допустимо: {', '.join(UOMS)}"],
            )
        base_id = self._component_id(base_component) if base_component else None
        designation = self._designation(designation, exclude=None)
        seq, manual = self._issue_sequence(project, item_type, group, sequence_number)
        row = ItemMaster(
            project_code=project,
            item_type=item_type,
            group_code=group,
            sequence_number=seq,
            name=name.strip(),
            uom=uom,
            base_component=base_id,
            repo_url=(repo_url or None),
            designation=designation,
            created_by=self.user_id,
        )
        self.session.add(row)
        self.session.flush()
        # в журнале изделие адресуется артикулом — бизнес-ключ для людей (entity_key)
        write_audit(
            self.session,
            self.user,
            "item_master",
            "create",
            entity_key=_sku_of(row),
            payload={"name": row.name, "номер задан вручную": manual},
        )
        return row

    def _designation(self, value: object, *, exclude: int | None) -> str | None:
        """Обозначение ЕСКД: без лишних пробелов, в верхнем регистре, ≤32 символа, уникально.

        Каноническая форма совпадает с нормализацией MPN (``normalize_mpn``) — так импорт находит
        изделие по обозначению из источника независимо от регистра (REQ-IMP-08, п. 1а).
        """
        if value is None or not str(value).strip():
            return None
        designation = " ".join(str(value).split()).upper()
        if len(designation) > 32:
            raise ApiError(422, "VALIDATION_ERROR", "Обозначение ЕСКД длиннее 32 символов")
        clash = self.session.execute(
            select(ItemMaster.item_id).where(ItemMaster.designation == designation)
        ).scalar_one_or_none()
        if clash is not None and clash != exclude:
            raise ApiError(
                409, "CONFLICT", f"Обозначение {designation!r} уже используется другим изделием"
            )
        return designation

    def _component_id(self, mpn: str) -> int:
        row = self.session.execute(
            select(Component.component_id).where(Component.mpn == normalize_mpn(mpn))
        ).scalar_one_or_none()
        if row is None:
            raise ApiError(404, "NOT_FOUND", f"Компонент каталога {mpn!r} не найден")
        return row

    def get_item(self, sku: str, *, include_deleted: bool = False) -> ItemMaster:
        row = self.session.execute(
            select(ItemMaster).where(ItemMaster.display_sku == validate_sku(sku))
        ).scalar_one_or_none()
        if row is None:
            raise ApiError(404, "NOT_FOUND", f"Артикул {sku} не найден")
        if row.deleted_at is not None and not include_deleted:
            raise ApiError(404, "NOT_FOUND", f"Артикул {sku} удалён")
        return row

    def search_items(
        self,
        q: str | None,
        *,
        item_type: str | None = None,
        project: str | None = None,
        group: str | None = None,
        include_deleted: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ItemMaster], int]:
        stmt = select(ItemMaster)
        if not include_deleted:
            stmt = stmt.where(ItemMaster.deleted_at.is_(None))
        if q:
            pattern = (
                "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            )
            stmt = stmt.where(
                or_(
                    ItemMaster.display_sku.ilike(pattern, escape="\\"),
                    ItemMaster.name.ilike(pattern, escape="\\"),
                    ItemMaster.designation.ilike(pattern, escape="\\"),
                )
            )
        if item_type:
            stmt = stmt.where(ItemMaster.item_type == validate_item_type(item_type))
        if project:
            stmt = stmt.where(ItemMaster.project_code == project)
        if group:
            stmt = stmt.where(ItemMaster.group_code == group)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.session.scalars(
            stmt.order_by(
                ItemMaster.project_code,
                ItemMaster.item_type,
                ItemMaster.group_code,
                ItemMaster.sequence_number,
            )
            .limit(limit)
            .offset(offset)
        ).all()
        return list(rows), int(total)

    def update_item(self, sku: str, changes: dict[str, Any]) -> ItemMaster:
        row = self.get_item(sku)
        before = {
            "name": row.name,
            "uom": row.uom,
            "base_component": row.base_component,
            "repo_url": row.repo_url,
            "designation": row.designation,
        }
        if "name" in changes:
            name = changes["name"]
            if name is None or not str(name).strip():
                raise ApiError(422, "VALIDATION_ERROR", "Наименование обязательно")
            row.name = str(name).strip()
        if "uom" in changes and changes["uom"] is not None:
            if changes["uom"] not in UOMS:
                raise ApiError(
                    422, "VALIDATION_ERROR", f"Единица измерения {changes['uom']!r} неизвестна"
                )
            if row.revisions:
                raise ApiError(
                    409, "CONFLICT", "Единицу измерения нельзя менять у изделия с ревизиями"
                )
            row.uom = changes["uom"]
        if "base_component" in changes:
            row.base_component = (
                self._component_id(changes["base_component"]) if changes["base_component"] else None
            )
        if "repo_url" in changes:
            row.repo_url = changes["repo_url"] or None
        if "designation" in changes:
            row.designation = self._designation(changes["designation"], exclude=row.item_id)
        self.session.flush()
        after = {
            "name": row.name,
            "uom": row.uom,
            "base_component": row.base_component,
            "repo_url": row.repo_url,
            "designation": row.designation,
        }
        write_audit(
            self.session,
            self.user,
            "item_master",
            "update",
            entity_key=_sku_of(row),
            payload={"before": before, "after": after},
        )
        return row

    def delete_item(self, sku: str) -> ItemMaster:
        """Логическое удаление (REQ-ART-05): только без утверждённых ревизий и не используется."""
        row = self.get_item(sku)
        approved = (
            self.session.scalar(
                select(func.count())
                .select_from(ItemRevision)
                .where(
                    ItemRevision.item_id == row.item_id,
                    ItemRevision.status.in_(["Approved", "Obsolete"]),
                )
            )
            or 0
        )
        in_structures = (
            self.session.scalar(
                select(func.count())
                .select_from(StructureLine)
                .where(StructureLine.child_id == row.item_id)
            )
            or 0
        )
        in_products = (
            self.session.scalar(
                select(func.count())
                .select_from(ProductLine)
                .where(
                    or_(ProductLine.child_id == row.item_id, ProductLine.product_id == row.item_id)
                )
            )
            or 0
        )
        if approved or in_structures or in_products:
            raise ApiError(
                409,
                "CONFLICT",
                f"Артикул {sku} нельзя удалить",
                [
                    f"утверждённых ревизий: {approved}",
                    f"вхождений в составы: {in_structures}",
                    f"вхождений в продукты: {in_products}",
                ],
            )
        row.deleted_at = datetime.now(UTC)
        self.session.flush()
        write_audit(self.session, self.user, "item_master", "delete", entity_key=_sku_of(row))
        return row

    # --- где используется (REQ-EXP-03) ---------------------------------------------------------
    def where_used(self, item: ItemMaster) -> WhereUsed:
        rows = self.session.execute(
            select(StructureLine, ItemRevision, ItemMaster)
            .join(ItemRevision, ItemRevision.revision_id == StructureLine.parent_rev_id)
            .join(ItemMaster, ItemMaster.item_id == ItemRevision.item_id)
            .where(StructureLine.child_id == item.item_id)
            .order_by(
                ItemMaster.project_code,
                ItemMaster.item_type,
                ItemMaster.group_code,
                ItemMaster.sequence_number,
                ItemRevision.revision_code,
            )
        ).all()
        entries = [
            WhereUsedEntry(
                line_id=sl.line_id,
                parent_sku=_sku_of(parent),
                parent_name=parent.name,
                parent_type=parent.item_type,
                revision_code=r.revision_code,
                revision_status=r.status,
                quantity=sl.quantity,
                source_system=sl.source_system,
                ref_des=list(sl.ref_des),
            )
            for sl, r, parent in rows
        ]
        prods = self.session.execute(
            select(ProductLine, ItemMaster)
            .join(ItemMaster, ItemMaster.item_id == ProductLine.product_id)
            .where(ProductLine.child_id == item.item_id)
        ).all()
        products = [
            ProductUsage(
                _sku_of(p), p.name, pl.quantity, pl.selection_rule, pl.valid_from, pl.valid_to
            )
            for pl, p in prods
        ]
        # цепочки вверх до продуктов P по составам (без циклов)
        edges: dict[int, set[int]] = {}
        for child_id, parent_id in self.session.execute(
            select(StructureLine.child_id, ItemRevision.item_id)
            .join(ItemRevision, ItemRevision.revision_id == StructureLine.parent_rev_id)
            .where(StructureLine.child_id.is_not(None))
        ):
            if child_id is not None:
                edges.setdefault(child_id, set()).add(parent_id)
        skus = {
            i.item_id: _sku_of(i) for i in self.session.scalars(select(ItemMaster))
        }  # реестр мал — проще целиком
        types = {i.item_id: i.item_type for i in self.session.scalars(select(ItemMaster))}

        chains: list[list[str]] = []
        seen_products = {p.product_sku for p in products}

        def walk(node: int, path: list[str], visited: set[int]) -> None:
            for parent in sorted(edges.get(node, ())):
                if parent in visited:
                    continue
                next_path = [*path, skus[parent]]
                if types.get(parent) == "P" and skus[parent] not in seen_products:
                    chains.append(next_path)
                walk(parent, next_path, {*visited, parent})

        walk(item.item_id, [_sku_of(item)], {item.item_id})
        return WhereUsed(entries=entries, products=products, chains=chains)


class ComponentService:
    """Каталог покупных изделий по MPN (REQ-ART-08, REQ-ART-09)."""

    def __init__(self, session: Session, user: Principal) -> None:
        self.session = session
        self.user = user

    def create(
        self,
        mpn: str,
        description: str,
        *,
        manufacturer: str | None = None,
        uom: str = "шт",
        analogs: list[str] | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> Component:
        mpn = normalize_mpn(mpn)
        if not mpn:
            raise ApiError(422, "VALIDATION_ERROR", "MPN обязателен")
        if not description.strip():
            raise ApiError(422, "VALIDATION_ERROR", "Описание обязательно")
        if uom not in UOMS:
            raise ApiError(422, "VALIDATION_ERROR", f"Единица измерения {uom!r} неизвестна")
        if (
            self.session.execute(
                select(Component.component_id).where(Component.mpn == mpn)
            ).scalar_one_or_none()
            is not None
        ):
            raise ApiError(409, "CONFLICT", f"Компонент с MPN {mpn!r} уже существует")
        row = Component(
            mpn=mpn,
            manufacturer=(manufacturer or None),
            description=description.strip(),
            uom=uom,
            analogs=[normalize_mpn(a) for a in (analogs or []) if a.strip()],
            attrs=attrs or {},
            created_by=self._user_id(),
        )
        self.session.add(row)
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "component",
            "create",
            entity_id=row.component_id,
            payload={"mpn": row.mpn, "description": row.description},
        )
        return row

    def _user_id(self) -> int:
        if self.user.user_id is not None:
            return self.user.user_id
        uid = RegistryService(self.session, self.user).user_id
        return uid

    def get(self, mpn: str) -> Component:
        row = self.session.execute(
            select(Component).where(Component.mpn == normalize_mpn(mpn))
        ).scalar_one_or_none()
        if row is None:
            raise ApiError(404, "NOT_FOUND", f"Компонент {mpn!r} не найден")
        return row

    def search(
        self, q: str | None, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[Component], int]:
        stmt = select(Component)
        if q:
            pattern = (
                "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            )
            stmt = stmt.where(
                or_(
                    Component.mpn.ilike(pattern, escape="\\"),
                    Component.description.ilike(pattern, escape="\\"),
                )
            )
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.session.scalars(stmt.order_by(Component.mpn).limit(limit).offset(offset)).all()
        return list(rows), int(total)

    def update(self, mpn: str, changes: dict[str, Any]) -> Component:
        row = self.get(mpn)
        before = {
            k: getattr(row, k)
            for k in ("description", "manufacturer", "uom", "analogs", "is_mechatronic", "attrs")
        }
        if "description" in changes and changes["description"] is not None:
            if not str(changes["description"]).strip():
                raise ApiError(422, "VALIDATION_ERROR", "Описание обязательно")
            row.description = str(changes["description"]).strip()
        if "manufacturer" in changes:
            row.manufacturer = changes["manufacturer"] or None
        if "uom" in changes and changes["uom"] is not None:
            if changes["uom"] not in UOMS:
                raise ApiError(
                    422, "VALIDATION_ERROR", f"Единица измерения {changes['uom']!r} неизвестна"
                )
            row.uom = changes["uom"]
        if "analogs" in changes and changes["analogs"] is not None:
            row.analogs = [normalize_mpn(a) for a in changes["analogs"] if a.strip()]
        if "is_mechatronic" in changes and changes["is_mechatronic"] is not None:
            row.is_mechatronic = bool(changes["is_mechatronic"])
        if "attrs" in changes and changes["attrs"] is not None:
            row.attrs = dict(changes["attrs"])
        self.session.flush()
        after = {k: getattr(row, k) for k in before}
        write_audit(
            self.session,
            self.user,
            "component",
            "update",
            entity_id=row.component_id,
            payload={"mpn": row.mpn, "before": before, "after": after},
        )
        return row

    def where_used(self, component: Component) -> list[WhereUsedEntry]:
        rows = self.session.execute(
            select(StructureLine, ItemRevision, ItemMaster)
            .join(ItemRevision, ItemRevision.revision_id == StructureLine.parent_rev_id)
            .join(ItemMaster, ItemMaster.item_id == ItemRevision.item_id)
            .where(StructureLine.component_id == component.component_id)
            .order_by(
                ItemMaster.project_code,
                ItemMaster.item_type,
                ItemMaster.group_code,
                ItemMaster.sequence_number,
                ItemRevision.revision_code,
            )
        ).all()
        return [
            WhereUsedEntry(
                line_id=sl.line_id,
                parent_sku=_sku_of(parent),
                parent_name=parent.name,
                parent_type=parent.item_type,
                revision_code=r.revision_code,
                revision_status=r.status,
                quantity=sl.quantity,
                source_system=sl.source_system,
                ref_des=list(sl.ref_des),
            )
            for sl, r, parent in rows
        ]
