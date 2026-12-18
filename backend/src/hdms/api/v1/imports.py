"""Импорт составов (§8.1, §8.5): универсальный JSON, parts list QET файлом, универсальный CSV."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile

from hdms.api.deps import get_settings
from hdms.api.v1.registry import COMMON_RESPONSES, Db, Engineer
from hdms.api.v1.schemas import (
    ImportErrorOut,
    ImportLineIn,
    ImportReportOut,
    ImportRequest,
    LineChangeOut,
    NewComponentOut,
    ParentReportOut,
    ReleaseImportIn,
    ReleaseImportOut,
)
from hdms.core.config import Settings
from hdms.core.errors import ApiError
from hdms.domain.imports.models import ImportLine, ImportReport, ParentImport
from hdms.domain.imports.parsers import parse_altium_bom, parse_generic_csv, parse_qet_parts_list
from hdms.domain.imports.release import ReleaseImportService
from hdms.domain.imports.service import ImportService
from hdms.domain.registry.sku import validate_sku

router = APIRouter(prefix="/import", tags=["import"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
RESPONSES = {
    **COMMON_RESPONSES,
    422: {"description": "VALIDATION_ERROR / IMPORT_FAILED: ничего не изменено"},
}


def _to_report(report: ImportReport) -> ImportReportOut:
    return ImportReportOut(
        dry_run=report.dry_run,
        source_system=report.source_system,
        source_file=report.source_file,
        ok=report.ok,
        parents=[
            ParentReportOut(
                parent_sku=p.parent_sku,
                action=p.action,
                changes=[
                    LineChangeOut(kind=c.kind, key=c.key, before=c.before, after=c.after)
                    for c in p.changes
                ],
                errors=list(p.errors),
                warnings=list(p.warnings),
            )
            for p in report.parents
        ],
        new_components=[NewComponentOut(**c) for c in report.new_components],
        errors=[
            ImportErrorOut(parent_sku=e.parent_sku, message=e.message, row=e.row)
            for e in report.errors
        ],
    )


def _line(line: ImportLineIn) -> ImportLine:
    return ImportLine(
        child_sku=line.child_sku,
        mpn=line.mpn,
        description=line.description,
        manufacturer=line.manufacturer,
        quantity=line.quantity,
        uom=line.uom,
        ref_des=list(line.ref_des),
        material_quantities=list(line.material_quantities),
    )


@router.post(
    "", operation_id="importStructures", response_model=ImportReportOut, responses=RESPONSES
)
def import_structures(
    body: ImportRequest, user: Engineer, db: Db, settings: SettingsDep
) -> ImportReportOut:
    """Универсальный импорт (§8.5): dry_run — только отчёт; применение атомарно (REQ-IMP-02)."""
    svc = ImportService(db, user, settings)
    report = svc.run(
        body.source_system,
        [
            ParentImport(parent_sku=a.parent_sku, lines=[_line(ln) for ln in a.lines])
            for a in body.assemblies
        ],
        source_file=body.source_file or body.tool,
        dry_run=body.dry_run,
    )
    if not body.dry_run:
        db.commit()
    return _to_report(report)


@router.post(
    "/qet/file", operation_id="importQetFile", response_model=ImportReportOut, responses=RESPONSES
)
async def import_qet_file(
    user: Engineer,
    db: Db,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    parent_sku: Annotated[str, Form()],
    dry_run: Annotated[bool, Form()] = True,
) -> ImportReportOut:
    """`doc/parts list*.csv` вручную (без git — импорт с релиза по тегу в следующем срезе)."""
    text = (await file.read()).decode("utf-8-sig")
    lines = parse_qet_parts_list(text)
    svc = ImportService(db, user, settings)
    report = svc.run(
        "ECAD",
        [ParentImport(parent_sku=validate_sku(parent_sku), lines=lines)],
        source_file=file.filename,
        dry_run=dry_run,
    )
    if not dry_run:
        db.commit()
    return _to_report(report)


@router.post(
    "/csv", operation_id="importCsvFile", response_model=ImportReportOut, responses=RESPONSES
)
async def import_csv_file(
    user: Engineer,
    db: Db,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    source_system: Annotated[str, Form()],
    dry_run: Annotated[bool, Form()] = True,
    parent_sku: Annotated[str | None, Form()] = None,
) -> ImportReportOut:
    """Универсальный CSV §8.5 с колонкой parent_sku (или одним parent_sku для всего файла)."""
    if source_system not in ("MCAD", "ECAD", "PCB", "GENERIC"):
        raise ApiError(422, "VALIDATION_ERROR", f"Неизвестный source_system {source_system!r}")
    text = (await file.read()).decode("utf-8-sig")
    parents = parse_generic_csv(text, parent_sku)
    report = ImportService(db, user, settings).run(
        source_system, parents, source_file=file.filename, dry_run=dry_run
    )
    if not dry_run:
        db.commit()
    return _to_report(report)


# --- импорт с релиза по тегу (REQ-IMP-09, 10, 11) ----------------------------------------------


def _release_out(result) -> ReleaseImportOut:  # type: ignore[no-untyped-def]
    return ReleaseImportOut(
        report=_to_report(result.report),
        revision_code=result.revision.revision_code if result.revision else None,
        tag=result.tag,
        commit=result.commit,
        files=result.files,
        params=result.params,
    )


@router.post(
    "/qet", operation_id="importQetRelease", response_model=ReleaseImportOut, responses=RESPONSES
)
def import_qet_release(
    body: ReleaseImportIn, user: Engineer, db: Db, settings: SettingsDep
) -> ReleaseImportOut:
    """Ревизия E из тега (repo_url изделия): parts list*.csv → состав, doc/ → файлы."""
    result = ReleaseImportService(db, user, settings).run(
        "ECAD", body.parent_sku, body.tag, dry_run=body.dry_run
    )
    if not body.dry_run:
        db.commit()
    return _release_out(result)


@router.post(
    "/altium",
    operation_id="importAltiumRelease",
    response_model=ReleaseImportOut,
    responses=RESPONSES,
)
def import_altium_release(
    body: ReleaseImportIn, user: Engineer, db: Db, settings: SettingsDep
) -> ReleaseImportOut:
    """Ревизия B из тега: Bill of Materials → состав, board_options.txt → params, doc/ → файлы."""
    result = ReleaseImportService(db, user, settings).run(
        "PCB", body.parent_sku, body.tag, dry_run=body.dry_run
    )
    if not body.dry_run:
        db.commit()
    return _release_out(result)


@router.post(
    "/qet/archive",
    operation_id="importQetArchive",
    response_model=ReleaseImportOut,
    responses=RESPONSES,
)
async def import_qet_archive(
    user: Engineer,
    db: Db,
    settings: SettingsDep,
    archive: Annotated[UploadFile, File()],
    parent_sku: Annotated[str, Form()],
    tag: Annotated[str, Form()],
    commit_sha: Annotated[str, Form()],
    dry_run: Annotated[bool, Form()] = True,
) -> ReleaseImportOut:
    """Тот же коммит архивом (zip/tar.gz корня репозитория), SHA вручную (REQ-IMP-09)."""
    data = await archive.read()
    result = ReleaseImportService(db, user, settings).run_archive(
        "ECAD",
        parent_sku,
        tag,
        commit_sha,
        data,
        archive.filename or "archive.zip",
        dry_run=dry_run,
    )
    if not dry_run:
        db.commit()
    return _release_out(result)


@router.post(
    "/altium/archive",
    operation_id="importAltiumArchive",
    response_model=ReleaseImportOut,
    responses=RESPONSES,
)
async def import_altium_archive(
    user: Engineer,
    db: Db,
    settings: SettingsDep,
    archive: Annotated[UploadFile, File()],
    parent_sku: Annotated[str, Form()],
    tag: Annotated[str, Form()],
    commit_sha: Annotated[str, Form()],
    dry_run: Annotated[bool, Form()] = True,
) -> ReleaseImportOut:
    data = await archive.read()
    result = ReleaseImportService(db, user, settings).run_archive(
        "PCB", parent_sku, tag, commit_sha, data, archive.filename or "archive.zip", dry_run=dry_run
    )
    if not dry_run:
        db.commit()
    return _release_out(result)


@router.post(
    "/altium/file",
    operation_id="importAltiumBomFile",
    response_model=ImportReportOut,
    responses=RESPONSES,
)
async def import_altium_bom_file(
    user: Engineer,
    db: Db,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    parent_sku: Annotated[str, Form()],
    dry_run: Annotated[bool, Form()] = True,
) -> ImportReportOut:
    """Только Bill of Materials без релиза (cp1251, `,`)."""
    lines = parse_altium_bom(await file.read())
    report = ImportService(db, user, settings).run(
        "PCB",
        [ParentImport(parent_sku=validate_sku(parent_sku), lines=lines)],
        source_file=file.filename,
        dry_run=dry_run,
    )
    if not dry_run:
        db.commit()
    return _to_report(report)
