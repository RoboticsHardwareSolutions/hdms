"""Импорт ревизии E/B из релиза (REQ-IMP-09, REQ-IMP-10, REQ-IMP-11): тег → коммит → doc/ + состав.

Ориентир — Teamcenter: ревизия создаётся из зафиксированного состояния (revision из release),
источник (репозиторий, тег, коммит) сохраняется в её атрибутах; повторная загрузка того же
состояния идемпотентна (REQ-IMP-10).
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.core.principal import Principal
from hdms.db.models import ItemMaster, ItemRevision
from hdms.domain.imports.models import ImportLine, ImportReport, ParentImport, ParentReport
from hdms.domain.imports.parsers import parse_altium_bom, parse_board_options, parse_qet_parts_list
from hdms.domain.imports.service import ImportService
from hdms.domain.registry.service import RegistryService
from hdms.domain.revisions.service import FileIn
from hdms.services.git import (
    ArchiveReleaseFetcher,
    Release,
    ReleaseFetcher,
    validate_commit,
    validate_tag,
)


@dataclass(frozen=True)
class SourceConfig:
    item_type: str
    source_system: str
    parser: Callable[[bytes], list[ImportLine]]
    list_pattern: str
    file_roles: tuple[tuple[str, str], ...]


SOURCES: dict[str, SourceConfig] = {
    "ECAD": SourceConfig(
        item_type="E",
        source_system="ECAD",
        parser=lambda data: parse_qet_parts_list(data.decode("utf-8-sig")),
        list_pattern=r"^doc/parts list[^/]*\.csv$",
        file_roles=((r"\.pdf$", "schematic"), (r"\.csv$", "other"), (r"\.png$", "other")),
    ),
    "PCB": SourceConfig(
        item_type="B",
        source_system="PCB",
        parser=parse_altium_bom,
        list_pattern=r"^doc/pcb/Bill of Materials[^/]*\.csv$",
        file_roles=(
            (r"^doc/pcb/gerber/", "pcb"),
            (r"\.pdf$", "pcb"),
            (r"\.csv$", "other"),
            (r"\.step$", "model"),
            (r"\.txt$", "other"),
            (r"\.png$", "other"),
        ),
    ),
}


@dataclass
class ReleaseImportResult:
    report: ImportReport
    revision: ItemRevision | None
    commit: str | None
    tag: str
    files: list[str]
    params: dict[str, object] = field(default_factory=dict)


class ReleaseImportService:
    def __init__(
        self,
        session: Session,
        user: Principal,
        settings: Settings,
        fetcher: ReleaseFetcher | None = None,
    ) -> None:
        self.session = session
        self.user = user
        self.settings = settings
        self.fetcher = fetcher or ReleaseFetcher()
        self.imports = ImportService(session, user, settings)
        self.revisions = self.imports.revisions
        self.registry: RegistryService = self.imports.registry

    # --- по тегу (REQ-IMP-09) ------------------------------------------------------------------
    def run(self, source: str, parent_sku: str, tag: str, *, dry_run: bool) -> ReleaseImportResult:
        cfg = SOURCES[source]
        validate_tag(tag)
        item = self._item(cfg, parent_sku, tag)
        existing = self._revision_for_tag(item, tag)
        if existing is not None:
            return self._unchanged(cfg, item, existing, dry_run)
        release = self.fetcher.fetch(item.repo_url or "", tag, self.settings)
        return self._apply_release(cfg, item, release, dry_run=dry_run)

    # --- архивом коммита (REQ-IMP-09) -----------------------------------------------------------
    def run_archive(
        self,
        source: str,
        parent_sku: str,
        tag: str,
        commit: str,
        data: bytes,
        filename: str,
        *,
        dry_run: bool,
    ) -> ReleaseImportResult:
        cfg = SOURCES[source]
        validate_tag(tag)
        validate_commit(commit)
        item = self._item(cfg, parent_sku, tag)
        existing = self._revision_for_tag(item, tag)
        if existing is not None:
            return self._unchanged(cfg, item, existing, dry_run)
        release = ArchiveReleaseFetcher().from_upload(
            item.repo_url or "", tag, commit, data, filename
        )
        return self._apply_release(cfg, item, release, dry_run=dry_run)

    # --- общий путь ----------------------------------------------------------------------------
    def _item(self, cfg: SourceConfig, parent_sku: str, tag: str) -> ItemMaster:
        item = self.registry.get_item(parent_sku)
        if item.item_type != cfg.item_type:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"{parent_sku} имеет тип {item.item_type}, релиз {cfg.source_system} "
                f"импортируется в {cfg.item_type}",
            )
        if not item.repo_url:
            raise ApiError(
                422, "VALIDATION_ERROR", f"У {parent_sku} не задан repo_url — укажите репозиторий"
            )
        return item

    def _apply_release(
        self, cfg: SourceConfig, item: ItemMaster, release: Release, *, dry_run: bool
    ) -> ReleaseImportResult:
        draft = self.revisions.draft(item)
        if draft is not None and draft.source_tag and draft.source_tag != release.tag:
            raise ApiError(
                409,
                "CONFLICT",
                f"Черновик {draft.revision_code} создан из тега {draft.source_tag}; "
                "удалите или утвердите его",
            )
        list_file = release.find(cfg.list_pattern)
        if list_file is None:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"В релизе {release.tag} нет файла спецификации ({cfg.list_pattern})",
            )
        lines = cfg.parser(list_file.data)
        report = self.imports.run(
            cfg.source_system,
            [ParentImport(parent_sku=item.display_sku, lines=lines)],
            source_file=release.tag,
            dry_run=dry_run,
        )
        files = [f.path for f in release.files]
        params = self._params(cfg, release)
        if dry_run:
            if report.parents:
                report.parents[0].warnings.append(
                    f"файлов doc/: {len(files)}; коммит {release.commit[:12]}"
                )
            return ReleaseImportResult(report, draft, release.commit, release.tag, files, params)
        revision = self.revisions.draft(item)
        assert revision is not None  # после применения черновик есть
        revision.source_repo = release.repo_url
        revision.source_tag = release.tag
        revision.source_commit = release.commit
        revision.params = params
        if not (revision.change_note or "").strip():
            revision.change_note = f"Релиз {release.tag}"
        existing_names = {f.file_name for f in self.revisions.files(revision)}
        for f in release.files:
            if f.path in existing_names:
                continue
            self.revisions.add_file(
                item,
                revision,
                FileIn(
                    file_name=f.path,
                    file_role=self._file_role(cfg, f.path),
                    stream=io.BytesIO(f.data),
                ),
            )
        self.session.flush()
        parent = report.parents[0]
        parent.action = f"{parent.action.split(':')[0]}:{revision.revision_code}"
        parent.warnings.append(f"файлов doc/: {len(release.files)}; коммит {release.commit}")
        return ReleaseImportResult(report, revision, release.commit, release.tag, files, params)

    def _params(self, cfg: SourceConfig, release: Release) -> dict[str, object]:
        if cfg.source_system != "PCB":
            return {}
        options = release.find(r"^doc/pcb/board_options\.txt$")
        if not options:
            return {}
        params = parse_board_options(options.data)
        # файл с единственной таблицей [board_options] — раскрываем в плоские параметры ревизии
        if len(params) == 1:
            only = next(iter(params.values()))
            if isinstance(only, dict):
                return dict(only)
        return params

    @staticmethod
    def _file_role(cfg: SourceConfig, path: str) -> str:
        for pattern, role in cfg.file_roles:
            if re.search(pattern, path, flags=re.IGNORECASE):
                return role
        return "other"

    def _revision_for_tag(self, item: ItemMaster, tag: str) -> ItemRevision | None:
        return self.session.execute(
            select(ItemRevision).where(
                ItemRevision.item_id == item.item_id, ItemRevision.source_tag == tag
            )
        ).scalar_one_or_none()

    def _unchanged(
        self, cfg: SourceConfig, item: ItemMaster, revision: ItemRevision, dry_run: bool
    ) -> ReleaseImportResult:
        report = ImportReport(
            dry_run=dry_run, source_system=cfg.source_system, source_file=revision.source_tag
        )
        parent = ParentReport(
            parent_sku=item.display_sku, action=f"unchanged:{revision.revision_code}"
        )
        parent.warnings.append(
            f"Тег {revision.source_tag} уже импортирован (ревизия {revision.revision_code})"
        )
        report.parents.append(parent)
        return ReleaseImportResult(
            report, revision, revision.source_commit or "", revision.source_tag or "", []
        )
