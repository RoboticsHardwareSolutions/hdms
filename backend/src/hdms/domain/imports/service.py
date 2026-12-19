"""Импорт составов (§8.1): разрешение позиций (REQ-IMP-08), проверки (REQ-IMP-03), dry-run отчёт
с диффом (REQ-IMP-06), идемпотентность (REQ-IMP-04), атомарное применение (REQ-IMP-02, REQ-IMP-05).

Ориентир — Teamcenter: импорт BOM идёт в рабочую ревизию, сравнивается с выпущенной,
добавленные/удалённые/изменённые строки; повторная загрузка того же файла ничего не меняет.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from hdms.core.audit import write_audit
from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.core.principal import Principal
from hdms.db.models import Component, ItemMaster, ItemRevision, Project, StructureLine
from hdms.domain.imports.models import (
    SOURCES,
    ImportError_,
    ImportLine,
    ImportReport,
    LineChange,
    ParentImport,
    ParentReport,
)
from hdms.domain.registry.service import normalize_mpn
from hdms.domain.registry.sku import CYRILLIC_LOOKALIKES, SKU_RE, cyrillic_chars
from hdms.domain.revisions.service import RevisionService

# допустимые типы потомков по типу родителя (REQ-ART-06; дубль триггера hdms_nesting_guard);
# компонент каталога допустим везде, кроме P. Сборка A под электрикой E — схема ссылается
# на сборочный узел с обозначением ЕСКД (привод, модуль питания)
NESTING = {"A": "ADEBCG", "E": "AEBCD", "B": "BE", "C": "ED"}
STRUCTURED_TYPES = set(NESTING)
# заглушка вместо MPN в источнике (qguide предупреждает о таких позициях): импорт не блокирует
UNKNOWN_MPN = re.compile(r"^UNKNOWN", re.IGNORECASE)
# похоже на артикул, но нарушает маску (GAB.ZY.0001, GAX.ZY.00001): может быть и MPN такого вида,
# поэтому предупреждение, а не ошибка (REQ-IMP-08, п. 2а)
SKU_LIKE = re.compile(r"^[A-Z]{3}\.[A-Z0-9]{2}\.[0-9]{1,6}$")


@dataclass
class ResolvedLine:
    key: str
    child: ItemMaster | None
    component: Component | None
    create_mpn: str | None  # компонент будет создан при применении
    description: str | None
    manufacturer: str | None
    uom: str
    quantity: Decimal
    ref_des: list[str]
    row: int | None
    analogs: list[str] = field(default_factory=list)
    attrs: dict[str, str] = field(default_factory=dict)
    note: str | None = None  # предупреждение по строке (например, SKU_LIKE_MPN)


@dataclass
class PreparedParent:
    item: ItemMaster
    lines: list[ResolvedLine]
    draft: ItemRevision | None
    baseline_lines: list[
        StructureLine
    ]  # позиции этого источника в черновике (или в последней утверждённой)
    report: ParentReport


class ImportService:
    def __init__(self, session: Session, user: Principal, settings: Settings) -> None:
        self.session = session
        self.user = user
        self.revisions = RevisionService(session, user, settings)
        self.registry = self.revisions.registry
        self._projects: set[str] | None = None  # зарегистрированные проекты xx, читаются один раз

    # --- публичная точка -------------------------------------------------------------------------
    def run(
        self,
        source_system: str,
        parents: list[ParentImport],
        *,
        source_file: str | None,
        dry_run: bool,
    ) -> ImportReport:
        if source_system not in SOURCES:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Неизвестный source_system {source_system!r}",
                list(SOURCES),
            )
        report = ImportReport(dry_run=dry_run, source_system=source_system, source_file=source_file)
        prepared: list[PreparedParent] = []
        for parent in parents:
            prepared_parent = self._prepare(parent, source_system, report)
            if prepared_parent is not None:
                prepared.append(prepared_parent)
        self._check_cycles(prepared, report)
        if not report.ok:
            if dry_run:
                return report
            details = [e.message for e in report.errors] + [
                f"{pr.parent_sku}: {msg}" for pr in report.parents for msg in pr.errors
            ]
            raise ApiError(422, "IMPORT_FAILED", "Импорт отклонён, ничего не изменено", details)
        if dry_run:
            return report
        self._apply(prepared, source_system, report, source_file)
        return report

    # --- подготовка: разрешение, проверки, дифф -----------------------------------------------
    def _prepare(
        self, parent: ParentImport, source: str, report: ImportReport
    ) -> PreparedParent | None:
        try:
            item = self.registry.get_item(parent.parent_sku, include_deleted=True)
        except ApiError as exc:
            report.errors.append(
                ImportError_(parent.parent_sku, f"Родитель {parent.parent_sku}: {exc.message}")
            )
            return None
        preport = ParentReport(parent_sku=item.display_sku, action="")
        report.parents.append(preport)
        if item.deleted_at is not None:
            preport.errors.append("Родитель удалён")
        if item.item_type not in STRUCTURED_TYPES:
            preport.errors.append(
                f"У изделия типа {item.item_type} не может быть состава (REQ-ART-06)"
            )
        approved = self.revisions.latest_approved(item)
        draft = self.revisions.draft(item)
        baseline_rev = draft or approved
        baseline = self._source_lines(baseline_rev, source) if baseline_rev else []
        resolved: list[ResolvedLine] = []
        unknown_rows: list[str] = []
        keys: dict[str, int] = {}
        refdes_owner: dict[str, str] = {}
        for index, line in enumerate(parent.lines, start=1):
            num = line.row or index  # номер строки в источнике; для JSON/CSV — порядковый номер
            try:
                r = self._resolve(line, item, source)
            except ApiError as exc:
                message = f"строка {num}: {exc.message}"
                if exc.details and exc.details != [f"row {line.row}"]:
                    message += " — " + "; ".join(exc.details)
                preport.errors.append(message)
                continue
            if r.key in keys:
                preport.errors.append(f"Позиция {r.key} повторяется (строки {keys[r.key]} и {num})")
                continue
            keys[r.key] = num
            for ref in r.ref_des:
                other = refdes_owner.get(ref)
                if other is not None and other != r.key:
                    preport.errors.append(
                        f"RefDes {ref} встречается дважды: {other} и {r.key} (строка {num})"
                    )
                refdes_owner[ref] = r.key
            if r.child is None and UNKNOWN_MPN.match(r.key):
                unknown_rows.append(str(num))
            if r.note:
                preport.warnings.append(f"{r.note}; строка {num}")
            if r.create_mpn and not any(c["mpn"] == r.create_mpn for c in report.new_components):
                report.new_components.append(
                    {"mpn": r.create_mpn, "description": r.description or r.create_mpn}
                )
            resolved.append(r)
        if unknown_rows:
            preport.warnings.append(
                f"UNKNOWN_MPN: заглушка «Unknown…» вместо MPN — позиция реальная, "
                f"артикул неизвестен; строки {', '.join(unknown_rows)}"
            )
        preport.changes = self._diff(baseline, resolved)
        if draft is None:
            preport.action = "unchanged" if not preport.changes else "created"
        else:
            preport.action = "unchanged" if not preport.changes else "updated"
        return PreparedParent(
            item=item, lines=resolved, draft=draft, baseline_lines=baseline, report=preport
        )

    def _resolve(self, line: ImportLine, parent: ItemMaster, source: str) -> ResolvedLine:
        if not line.child_sku and not line.mpn:
            raise ApiError(
                422, "VALIDATION_ERROR", "У позиции нет ни обозначения, ни MPN", [f"row {line.row}"]
            )
        # обозначение ведёт на собственное изделие; в ECAD/PCB обозначение и MPN — одно поле
        marking = (line.child_sku or line.mpn or "").strip()
        child, note = self._own_item(marking, parent)
        component: Component | None = None
        create_mpn: str | None = None
        if child is None:
            if not line.mpn:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    f"Обозначение {marking!r}: изделие реестра с таким артикулом или обозначением "
                    f"не найдено, MPN не задан",
                    [f"row {line.row}"],
                )
            mpn = normalize_mpn(line.mpn)
            component = self.session.execute(
                select(Component).where(Component.mpn == mpn)
            ).scalar_one_or_none()
            if component is None:
                uom = line.uom or "шт"
                if uom != "шт":
                    # материалы заводятся в каталоге заранее (REQ-ART-08), сами не создаются
                    raise ApiError(
                        404,
                        "NOT_FOUND",
                        f"Компонент {line.mpn!r} ({uom}) не найден в каталоге — заведите материал",
                        [f"row {line.row}"],
                    )
                create_mpn = mpn
        uom = child.uom if child else (component.uom if component else (line.uom or "шт"))
        if line.uom and line.uom != uom:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Единица измерения источника {line.uom!r} ≠ единице потомка {uom!r} (REQ-DM-04)",
                [f"row {line.row}"],
            )
        quantity = line.quantity
        if line.material_quantities and uom != "шт":
            if any(q is None for q in line.material_quantities):
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "У материала нет «Количества материала» у одного из экземпляров",
                    [f"row {line.row}"],
                )
            quantity = sum((q for q in line.material_quantities if q is not None), Decimal(0))
            if quantity <= 0:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "Сумма «Количества материала» должна быть больше 0",
                    [f"row {line.row}"],
                )
        if quantity <= 0:
            raise ApiError(
                422, "VALIDATION_ERROR", "Количество должно быть больше 0", [f"row {line.row}"]
            )
        key = child.display_sku if child else normalize_mpn(line.mpn or "")
        return ResolvedLine(
            key=key,
            child=child,
            component=component,
            create_mpn=create_mpn,
            description=line.description,
            manufacturer=line.manufacturer,
            uom=uom,
            quantity=quantity,
            ref_des=list(line.ref_des),
            row=line.row,
            analogs=list(line.analogs),
            attrs=dict(line.attrs),
            note=note,
        )

    def _own_item(self, marking: str, parent: ItemMaster) -> tuple[ItemMaster | None, str | None]:
        """Обозначение источника → (изделие реестра, предупреждение); None — не своё изделие.

        REQ-IMP-08: п. 1 — маска ``xxY.zz.nnnnn`` в зарегистрированном проекте → артикул;
        п. 1а — обозначение ЕСКД изделия реестра (``3111.10010.000``) → его артикул, в том
        числе когда обозначением оказался код вида артикула (у которого нет своего артикула
        или проект не ведётся); п. 1б — маска, но проект не ведётся в системе → не артикул,
        а чужой код (RHP.BP.00131); п. 2 — кириллица вместо латиницы → ошибка;
        п. 2а — нарушает маску → MPN с предупреждением.
        """
        folded = " ".join(marking.split()).upper()  # каноническая форма обозначения реестра
        latin = "".join(CYRILLIC_LOOKALIKES.get(ch, ch) for ch in folded)
        by_designation = self.session.execute(
            select(ItemMaster).where(ItemMaster.designation == folded)
        ).scalar_one_or_none()
        own: ItemMaster | None
        note: str | None = None
        if SKU_RE.match(folded) and folded[:2] in self._known_projects():
            try:
                own = self.registry.get_item(folded, include_deleted=True)
            except ApiError as exc:
                if exc.status_code != 404:
                    raise
                if by_designation is None:
                    raise ApiError(
                        404,
                        "NOT_FOUND",
                        f"Артикул {folded!r} не найден в реестре (обозначение совпадает с маской "
                        f"xxY.zz.nnnnn — REQ-IMP-08, п. 1)",
                    ) from exc
                own = by_designation  # п. 1а: обозначение другого изделия, а не артикул
        elif SKU_RE.match(folded):
            if by_designation is None:
                return None, (
                    f"SKU_LIKE_MPN: обозначение {folded!r} совпадает с маской артикула, "
                    f"но проект {folded[:2]} не зарегистрирован — разрешено как MPN"
                )
            own = by_designation
        elif SKU_RE.match(latin):
            # похоже на артикул, но набрано кириллицей — молча делать компонентом каталога нельзя
            i, ch, latin_letter = cyrillic_chars(folded)[0]
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Артикул {marking!r} содержит кириллицу",
                [f"символ {i + 1} «{ch}» похож на «{latin_letter}»"],
            )
        elif SKU_LIKE.match(latin):
            # похоже на артикул с ошибкой, но может быть и MPN такого вида — предупреждение
            own, note = (
                None,
                (
                    f"SKU_LIKE_MPN: обозначение {marking!r} похоже на артикул xxY.zz.nnnnn, "
                    f"но не соответствует маске — разрешено как MPN; проверьте обозначение"
                ),
            )
        else:
            own = by_designation
        if own is None:
            return None, note
        if own.deleted_at is not None:
            suffix = "" if own.display_sku == folded else f" (обозначение {marking})"
            raise ApiError(409, "CONFLICT", f"Артикул {own.display_sku}{suffix} удалён")
        if parent.item_type not in NESTING or own.item_type not in NESTING[parent.item_type]:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Потомок типа {own.item_type} не допускается под родителем типа "
                f"{parent.item_type} (REQ-ART-06)",
            )
        return own, None

    def _known_projects(self) -> set[str]:
        if self._projects is None:
            self._projects = set(self.session.scalars(select(Project.project_code)))
        return self._projects

    def _source_lines(self, revision: ItemRevision, source: str) -> list[StructureLine]:
        rows = self.session.execute(
            select(StructureLine, ItemMaster, Component)
            .outerjoin(ItemMaster, ItemMaster.item_id == StructureLine.child_id)
            .outerjoin(Component, Component.component_id == StructureLine.component_id)
            .where(
                StructureLine.parent_rev_id == revision.revision_id,
                StructureLine.source_system == source,
            )
        ).all()
        return [sl for sl, _, _ in rows]

    @staticmethod
    def _key_of(sl: StructureLine, child: ItemMaster | None, comp: Component | None) -> str:
        if child is not None:
            return child.display_sku
        return comp.mpn if comp else f"#{sl.line_id}"

    def _diff(
        self, baseline: list[StructureLine], incoming: list[ResolvedLine]
    ) -> list[LineChange]:
        before: dict[str, tuple[StructureLine, str, list[str]]] = {}
        for sl in baseline:
            child = self.session.get(ItemMaster, sl.child_id) if sl.child_id else None
            comp = self.session.get(Component, sl.component_id) if sl.component_id else None
            before[self._key_of(sl, child, comp)] = (sl, str(sl.quantity), list(sl.ref_des))
        changes: list[LineChange] = []
        after = {r.key: r for r in incoming}
        for key, r in after.items():
            old = before.get(key)
            if old is None:
                changes.append(LineChange("added", key, "", f"{r.quantity}"))
            else:
                if Decimal(old[1]) != r.quantity:
                    changes.append(LineChange("qty", key, old[1], str(r.quantity)))
                if sorted(old[2]) != sorted(r.ref_des):
                    changes.append(
                        LineChange("refdes", key, ", ".join(old[2]), ", ".join(r.ref_des))
                    )
        for key in before:
            if key not in after:
                changes.append(LineChange("removed", key, before[key][1], ""))
        return changes

    def _check_cycles(self, prepared: list[PreparedParent], report: ImportReport) -> None:
        overrides: dict[int, set[int]] = {}
        items: dict[int, str] = {}
        for p in prepared:
            if p is None:
                continue
            overrides[p.item.item_id] = {r.child.item_id for r in p.lines if r.child is not None}
            items[p.item.item_id] = p.item.display_sku
        for p in prepared:
            if p is None:
                continue
            chain = self.revisions.find_cycle(p.item.item_id, overrides)
            if chain:
                text = " → ".join(items.get(i) or str(i) for i in chain)
                p.report.errors.append(f"Обнаружен цикл состава: {text} (REQ-DM-05)")

    # --- применение ---------------------------------------------------------------------------
    def _apply(
        self,
        prepared: list[PreparedParent],
        source: str,
        report: ImportReport,
        source_file: str | None,
    ) -> None:
        for p in prepared:
            if not p.report.changes:
                continue  # без изменений — идемпотентно (REQ-IMP-04)
            revision = p.draft or self.revisions.create_revision(
                p.item,
                change_note=f"Импорт {source}: {source_file or ''}".strip(": "),
                notice_number=None,
            )
            for r in p.lines:
                if r.create_mpn:
                    component = Component(
                        mpn=r.create_mpn,
                        description=(r.description or r.create_mpn)[:255],
                        manufacturer=r.manufacturer,
                        uom=r.uom,
                        analogs=[normalize_mpn(a) for a in r.analogs if a.strip()],
                        attrs=r.attrs,
                        created_by=self.registry.user_id,
                    )
                    self.session.add(component)
                    self.session.flush()
                    r.component = component
                    r.create_mpn = None
            self.session.execute(
                delete(StructureLine).where(
                    StructureLine.parent_rev_id == revision.revision_id,
                    StructureLine.source_system == source,
                )
            )
            self.session.flush()
            for r in p.lines:
                self.session.add(
                    StructureLine(
                        parent_rev_id=revision.revision_id,
                        child_id=r.child.item_id if r.child else None,
                        component_id=r.component.component_id if r.component else None,
                        quantity=r.quantity,
                        source_system=source,
                        ref_des=r.ref_des,
                    )
                )
            self.session.flush()
            p.report.action = (
                f"created:{revision.revision_code}"
                if p.report.action == "created"
                else f"updated:{revision.revision_code}"
            )
            write_audit(
                self.session,
                self.user,
                "item_revision",
                f"import_{source.lower()}",
                entity_id=revision.revision_id,
                payload={
                    "sku": p.item.display_sku,
                    "revision": revision.revision_code,
                    "lines": len(p.lines),
                    "changes": len(p.report.changes),
                    "file": source_file,
                },
            )
