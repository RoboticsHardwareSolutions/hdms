"""Ревизии, состав, файлы и утверждение (§6, §5.2): REQ-LC-01…09, REQ-DM-01…07, REQ-NF-02.

Ориентир — Teamcenter: ItemRevision с датасетами (файлы) и BOM-line (состав); утверждение = release,
предыдущая ревизия автоматически становится Obsolete; where-used строится по ревизиям родителей.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, BinaryIO

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from hdms.core.audit import write_audit
from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.core.principal import Principal
from hdms.db.models import Component, ItemMaster, ItemRevision, RevisionFile, StructureLine
from hdms.domain.registry.service import RegistryService, normalize_mpn
from hdms.domain.registry.sku import parse_sku
from hdms.services.storage import StoredObject, TooLargeError, get_storage

FILE_ROLES = ("model", "drawing", "schematic", "pcb", "manual", "other")
MAX_REVISION_CODE = 99


@dataclass(frozen=True)
class LineIn:
    """Позиция состава, вводимая вручную (MANUAL)."""

    child_sku: str | None = None
    mpn: str | None = None
    quantity: Decimal = Decimal(1)
    ref_des: list[str] | None = None
    note: str | None = None


@dataclass(frozen=True)
class FileIn:
    file_name: str
    file_role: str
    stream: BinaryIO


@dataclass(frozen=True)
class LineOut:
    line_id: int
    source_system: str
    quantity: Decimal
    uom: str
    ref_des: list[str]
    note: str | None
    child_sku: str | None
    child_name: str | None
    child_type: str | None
    mpn: str | None
    component_description: str | None


class RevisionService:
    def __init__(self, session: Session, user: Principal, settings: Settings) -> None:
        self.session = session
        self.user = user
        self.settings = settings
        self.registry = RegistryService(session, user)

    # --- ревизии ---------------------------------------------------------------------------------
    def list_revisions(self, item: ItemMaster) -> list[ItemRevision]:
        return list(
            self.session.scalars(
                select(ItemRevision)
                .where(ItemRevision.item_id == item.item_id)
                .order_by(ItemRevision.revision_code)
            ).all()
        )

    def get_revision(self, item: ItemMaster, code: str) -> ItemRevision:
        row = self.session.execute(
            select(ItemRevision).where(
                ItemRevision.item_id == item.item_id, ItemRevision.revision_code == code.zfill(2)
            )
        ).scalar_one_or_none()
        if row is None:
            raise ApiError(404, "NOT_FOUND", f"Ревизия {code} артикула {_sku(item)} не найдена")
        return row

    def latest_approved(self, item: ItemMaster) -> ItemRevision | None:
        return self.session.execute(
            select(ItemRevision)
            .where(
                ItemRevision.item_id == item.item_id,
                ItemRevision.status.in_(["Approved", "Obsolete"]),
            )
            .order_by(ItemRevision.approved_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def draft(self, item: ItemMaster) -> ItemRevision | None:
        return self.session.execute(
            select(ItemRevision).where(
                ItemRevision.item_id == item.item_id, ItemRevision.status == "In_Development"
            )
        ).scalar_one_or_none()

    def create_revision(
        self, item: ItemMaster, *, change_note: str | None, notice_number: str | None
    ) -> ItemRevision:
        """REQ-LC-01: копия последней утверждённой, код следующий; второй черновик невозможен."""
        if self.draft(item) is not None:
            raise ApiError(409, "CONFLICT", f"У {_sku(item)} уже есть черновик")
        revisions = self.list_revisions(item)
        if len(revisions) >= MAX_REVISION_CODE:
            raise ApiError(409, "CONFLICT", "Исчерпаны коды ревизий 01..99")
        code = f"{max(int(r.revision_code) for r in revisions) + 1:02d}" if revisions else "01"
        if revisions and not (change_note or "").strip():
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Для новой ревизии укажите причину изменения (правило FFF, REQ-LC-06)",
            )
        source = self.latest_approved(item)
        row = ItemRevision(
            item_id=item.item_id,
            revision_code=code,
            status="In_Development",
            change_note=(change_note or None),
            notice_number=(notice_number or None),
            created_by=self.registry.user_id,
            params=dict(source.params) if source else {},
            source_repo=source.source_repo if source else None,
            source_tag=None,
            source_commit=None,
        )
        self.session.add(row)
        self.session.flush()
        if source is not None:  # файлы-ссылки и позиции состава копируются
            for f in source.files:
                self.session.add(
                    RevisionFile(
                        revision_id=row.revision_id,
                        file_name=f.file_name,
                        file_role=f.file_role,
                        storage_key=f.storage_key,
                        sha256=f.sha256,
                        size_bytes=f.size_bytes,
                        uploaded_by=self.registry.user_id,
                    )
                )
            for ln in source.lines:
                self.session.add(
                    StructureLine(
                        parent_rev_id=row.revision_id,
                        child_id=ln.child_id,
                        component_id=ln.component_id,
                        quantity=ln.quantity,
                        source_system=ln.source_system,
                        ref_des=list(ln.ref_des),
                        note=ln.note,
                    )
                )
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "item_revision",
            "create",
            entity_id=row.revision_id,
            payload={
                "sku": _sku(item),
                "revision": code,
                "копия": source.revision_code if source else None,
                "change_note": change_note,
            },
        )
        return row

    def delete_draft(self, item: ItemMaster, code: str) -> None:
        """Только черновик; состав и файлы удаляются каскадом (REQ-DM-07)."""
        row = self.get_revision(item, code)
        if row.status != "In_Development":
            raise ApiError(
                409, "IMMUTABLE", f"Ревизия {code} в статусе {row.status} — удалить нельзя"
            )
        self.session.execute(
            delete(StructureLine).where(StructureLine.parent_rev_id == row.revision_id)
        )
        self.session.execute(
            delete(RevisionFile).where(RevisionFile.revision_id == row.revision_id)
        )
        self.session.delete(row)
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "item_revision",
            "delete",
            entity_key=_sku(item),
            payload={"revision": code},
        )

    # --- состав (MANUAL) -------------------------------------------------------------------------
    def lines(self, revision: ItemRevision) -> list[LineOut]:
        rows = self.session.execute(
            select(StructureLine, ItemMaster, Component)
            .outerjoin(ItemMaster, ItemMaster.item_id == StructureLine.child_id)
            .outerjoin(Component, Component.component_id == StructureLine.component_id)
            .where(StructureLine.parent_rev_id == revision.revision_id)
            .order_by(StructureLine.line_id)
        ).all()
        return [
            LineOut(
                line_id=sl.line_id,
                source_system=sl.source_system,
                quantity=sl.quantity,
                uom=(child.uom if child else comp.uom),
                ref_des=list(sl.ref_des),
                note=sl.note,
                child_sku=_sku(child) if child else None,
                child_name=child.name if child else None,
                child_type=child.item_type if child else None,
                mpn=comp.mpn if comp else None,
                component_description=comp.description if comp else None,
            )
            for sl, child, comp in rows
        ]

    def _require_draft(self, revision: ItemRevision) -> None:
        if revision.status != "In_Development":
            raise ApiError(
                409,
                "IMMUTABLE",
                f"Ревизия {revision.revision_code} в статусе {revision.status}: "
                "изменяется только черновик",
            )

    def _resolve_child(self, line: LineIn) -> tuple[int | None, int | None]:
        if line.child_sku:
            parts = parse_sku(line.child_sku)
            child = self.registry.get_item(line.child_sku)
            if child.deleted_at is not None:
                raise ApiError(409, "CONFLICT", f"Артикул {parts} удалён и не допускается в состав")
            return child.item_id, None
        if line.mpn:
            comp = self.session.execute(
                select(Component).where(Component.mpn == normalize_mpn(line.mpn))
            ).scalar_one_or_none()
            if comp is None:
                raise ApiError(
                    404,
                    "NOT_FOUND",
                    f"Компонент {line.mpn!r} не найден в каталоге",
                    ["создайте его через POST /components"],
                )
            return None, comp.component_id
        raise ApiError(422, "VALIDATION_ERROR", "Нужен артикул или MPN")

    def replace_manual_lines(
        self, item: ItemMaster, revision: ItemRevision, lines: list[LineIn]
    ) -> list[LineOut]:
        """PUT: ручные позиции черновика заменяются целиком, импорты сохраняются (REQ-IMP-04)."""
        self._require_draft(revision)
        seen: set[tuple[str | None, str | None]] = set()
        seen_refdes: dict[str, str] = {}
        rows: list[StructureLine] = []
        for line in lines:
            if line.quantity <= 0:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "Количество должно быть больше 0",
                    [f"{line.child_sku or line.mpn}: {line.quantity}"],
                )
            child_id, component_id = self._resolve_child(line)
            key = (line.child_sku, normalize_mpn(line.mpn) if line.mpn else None)
            if key in seen:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "Позиция повторяется в списке",
                    [f"{line.child_sku or line.mpn}"],
                )
            seen.add(key)
            for ref in line.ref_des or []:
                other = seen_refdes.get(ref)
                if other is not None and other != key[0]:
                    raise ApiError(
                        422,
                        "VALIDATION_ERROR",
                        f"RefDes {ref} встречается дважды",
                        [other, key[0] or key[1] or ""],
                    )
                seen_refdes[ref] = key[0] or key[1] or ""
            rows.append(
                StructureLine(
                    parent_rev_id=revision.revision_id,
                    child_id=child_id,
                    component_id=component_id,
                    quantity=line.quantity,
                    source_system="MANUAL",
                    ref_des=list(line.ref_des or []),
                    note=line.note,
                )
            )
        self.session.execute(
            delete(StructureLine).where(
                StructureLine.parent_rev_id == revision.revision_id,
                StructureLine.source_system == "MANUAL",
            )
        )
        self.session.flush()
        for r in rows:
            self.session.add(r)
        self.session.flush()
        self._check_cycles(item, revision)
        write_audit(
            self.session,
            self.user,
            "item_revision",
            "lines_replace",
            entity_id=revision.revision_id,
            payload={
                "sku": _sku(item),
                "revision": revision.revision_code,
                "manual_lines": len(rows),
            },
        )
        return self.lines(revision)

    def find_cycle(
        self, start_item_id: int, overrides: dict[int, set[int]] | None = None
    ) -> list[int] | None:
        """REQ-DM-05: возвращает цепочку item_id, замыкающую цикл на start, или None.

        Граф — последние утверждённые ревизии всех изделий; ``overrides`` подменяет потомков
        заданных изделий (ревизия-кандидат или ещё не записанные строки импорта).
        """
        edges = self._structure_edges()
        if overrides:
            for parent, children in overrides.items():
                edges[parent] = set(children)
        found: list[int] | None = None

        def walk(node: int, path: tuple[int, ...]) -> None:
            nonlocal found
            if found:
                return
            for child in edges.get(node, ()):
                if child == start_item_id:
                    found = [*path, child]
                    return
                if child in path:
                    continue
                walk(child, (*path, child))

        walk(start_item_id, (start_item_id,))
        return found

    def _check_cycles(self, item: ItemMaster, candidate: ItemRevision | None = None) -> None:
        overrides = None
        if candidate is not None:
            own = (
                self.session.execute(
                    select(StructureLine.child_id).where(
                        StructureLine.parent_rev_id == candidate.revision_id,
                        StructureLine.child_id.is_not(None),
                    )
                )
                .scalars()
                .all()
            )
            overrides = {item.item_id: {c for c in own if c is not None}}
        chain = self.find_cycle(item.item_id, overrides)
        if chain:
            text = " → ".join(_sku_of(self.session, i) for i in chain)
            raise ApiError(409, "CONFLICT", f"Обнаружен цикл состава: {text}", ["REQ-DM-05"])

    def _structure_edges(self) -> dict[int, set[int]]:
        """Родитель → потомки по последним утверждённым ревизиям (если их нет — по черновикам)."""
        latest: dict[int, tuple[tuple[int, datetime], int]] = {}
        for rev_id, item_id, status, approved_at in self.session.execute(
            select(
                ItemRevision.revision_id,
                ItemRevision.item_id,
                ItemRevision.status,
                ItemRevision.approved_at,
            )
        ):
            rank = (
                2 if status in ("Approved", "Obsolete") else 1,
                approved_at or datetime.min.replace(tzinfo=UTC),
            )
            cur = latest.get(item_id)
            if cur is None or rank > cur[0]:
                latest[item_id] = (rank, rev_id)
        chosen = {rev_id for _, rev_id in latest.values()}
        edges: dict[int, set[int]] = {}
        for parent_id, child_id in self.session.execute(
            select(ItemRevision.item_id, StructureLine.child_id)
            .join(StructureLine, StructureLine.parent_rev_id == ItemRevision.revision_id)
            .where(StructureLine.child_id.is_not(None), ItemRevision.revision_id.in_(chosen))
        ):
            if child_id is not None:
                edges.setdefault(parent_id, set()).add(child_id)
        return edges

    # --- файлы (REQ-NF-02) -----------------------------------------------------------------------
    def add_file(self, item: ItemMaster, revision: ItemRevision, spec: FileIn) -> RevisionFile:
        self._require_draft(revision)
        name = spec.file_name.strip().lstrip("/")
        if not name or ".." in name.split("/"):
            raise ApiError(422, "VALIDATION_ERROR", f"Недопустимое имя файла {spec.file_name!r}")
        if spec.file_role not in FILE_ROLES:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Роль файла {spec.file_role!r} неизвестна",
                [f"допустимо: {', '.join(FILE_ROLES)}"],
            )
        exists = self.session.execute(
            select(RevisionFile.file_id).where(
                RevisionFile.revision_id == revision.revision_id, RevisionFile.file_name == name
            )
        ).scalar_one_or_none()
        if exists is not None:
            raise ApiError(
                409, "CONFLICT", f"Файл {name} уже загружен в ревизию {revision.revision_code}"
            )
        storage = get_storage(self.settings)
        try:
            stored: StoredObject = storage.put(
                spec.stream, limit_bytes=self.settings.max_upload_bytes
            )
        except TooLargeError as exc:
            raise ApiError(413, "VALIDATION_ERROR", str(exc)) from exc
        row = RevisionFile(
            revision_id=revision.revision_id,
            file_name=name,
            file_role=spec.file_role,
            storage_key=stored.key,
            sha256=stored.sha256,
            size_bytes=stored.size_bytes,
            uploaded_by=self.registry.user_id,
        )
        self.session.add(row)
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "revision_file",
            "upload",
            entity_id=row.file_id,
            payload={
                "sku": _sku(item),
                "revision": revision.revision_code,
                "file_name": name,
                "sha256": stored.sha256,
                "size": stored.size_bytes,
            },
        )
        return row

    def files(self, revision: ItemRevision) -> list[RevisionFile]:
        return list(
            self.session.scalars(
                select(RevisionFile)
                .where(RevisionFile.revision_id == revision.revision_id)
                .order_by(RevisionFile.file_name)
            ).all()
        )

    def get_file(self, file_id: int, revision: ItemRevision | None = None) -> RevisionFile:
        """Файл по id; с ревизией — файл обязан принадлежать ей (путь …/files/{id})."""
        row = self.session.get(RevisionFile, file_id)
        if row is None or (revision is not None and row.revision_id != revision.revision_id):
            raise ApiError(404, "NOT_FOUND", f"Файл {file_id} не найден")
        return row

    def open_file(self, row: RevisionFile) -> Any:
        return get_storage(self.settings).open(row.storage_key)

    # --- утверждение (REQ-LC-07, REQ-LC-08) ------------------------------------------------------
    def approve(
        self,
        item: ItemMaster,
        revision: ItemRevision,
        *,
        comment: str | None,
        notice_number: str | None,
    ) -> ItemRevision:
        if revision.status != "In_Development":
            raise ApiError(
                409,
                "IMMUTABLE",
                f"Ревизия {revision.revision_code} уже в статусе {revision.status}",
            )
        problems: list[str] = []
        if not self.files(revision):
            problems.append("(а) у ревизии нет ни одного файла")
        lines = self.lines(revision)
        for ln in lines:
            if ln.child_sku is not None:
                child = self.registry.get_item(ln.child_sku, include_deleted=True)
                if child.deleted_at is not None:
                    problems.append(f"(в) потомок {ln.child_sku} удалён")
                elif not self.list_revisions(child):
                    problems.append(f"(б) у потомка {ln.child_sku} нет ни одной ревизии")
        try:
            self._check_cycles(item, revision)
        except ApiError as exc:
            problems.append(f"(в) {exc.message}")
        if problems:
            raise ApiError(409, "CONFLICT", "Утверждение отклонено (REQ-LC-08)", problems)
        now = datetime.now(UTC)
        approver_id = (
            self.registry.user_id
        )  # вычисляем до изменений: SELECT не должен вызывать autoflush
        previous = self.session.execute(
            select(ItemRevision).where(
                ItemRevision.item_id == item.item_id, ItemRevision.status == "Approved"
            )
        ).scalar_one_or_none()
        if previous is not None:  # REQ-LC-02: предыдущая Approved → Obsolete в той же транзакции
            previous.status = "Obsolete"
            write_audit(
                self.session,
                self.user,
                "item_revision",
                "obsolete",
                entity_id=previous.revision_id,
                payload={
                    "sku": _sku(item),
                    "revision": previous.revision_code,
                    "заменена": revision.revision_code,
                },
            )
        # status и approved_at меняются одной инструкцией (CHECK chk_approval)
        revision.status = "Approved"
        revision.approved_by = approver_id
        revision.approved_at = now
        if notice_number:
            revision.notice_number = notice_number
        if comment and comment.strip():
            # change_note защищён триггером только у неизменяемых ревизий — пока черновик, дополняем
            revision.change_note = (
                (revision.change_note or "")
                + ("\n" if revision.change_note else "")
                + f"Утверждено: {comment.strip()}"
            )
        self.session.flush()
        write_audit(
            self.session,
            self.user,
            "item_revision",
            "approve",
            entity_id=revision.revision_id,
            payload={
                "sku": _sku(item),
                "revision": revision.revision_code,
                "comment": comment,
                "notice_number": notice_number,
            },
        )
        return revision

    def audit_for_item(self, item: ItemMaster) -> list[dict[str, Any]]:
        rev_ids = select(ItemRevision.revision_id).where(ItemRevision.item_id == item.item_id)
        from hdms.db.models import AuditLog

        rows = self.session.scalars(
            select(AuditLog)
            .where(
                ((AuditLog.entity == "item_master") & (AuditLog.entity_key == _sku(item)))
                # события ревизий: по id живых ревизий или по артикулу (черновик удалён — id нет)
                | (
                    (AuditLog.entity == "item_revision")
                    & (AuditLog.entity_id.in_(rev_ids) | (AuditLog.entity_key == _sku(item)))
                )
                | (
                    (AuditLog.entity == "revision_file")
                    & (
                        AuditLog.entity_id.in_(
                            select(RevisionFile.file_id).where(
                                RevisionFile.revision_id.in_(rev_ids)
                            )
                        )
                    )
                )
            )
            .order_by(AuditLog.event_id.desc())
            .limit(500)
        ).all()
        return [
            {
                "at": a.at,
                "user_id": a.user_id,
                "entity": a.entity,
                "entity_id": a.entity_id,
                "entity_key": a.entity_key,
                "action": a.action,
                "payload": a.payload,
            }
            for a in rows
        ]


def _sku(item: ItemMaster) -> str:
    return f"{item.project_code}{item.item_type}.{item.group_code}.{item.sequence_number:05d}"


def _sku_of(session: Session, item_id: int) -> str:
    row = session.get(ItemMaster, item_id)
    return _sku(row) if row else str(item_id)
