"""Ревизии, состав, файлы, утверждение и журнал изделия (§6, §10, REQ-LC-*, REQ-NF-02)."""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from hdms.api.deps import Principal, get_settings, require_roles
from hdms.api.v1.registry import COMMON_RESPONSES, Db, Engineer
from hdms.api.v1.schemas import (
    ApproveIn,
    FileOut,
    LineIn,
    LineOut,
    RevisionDetailOut,
    RevisionIn,
    RevisionOut,
)
from hdms.core.config import Settings
from hdms.core.security import CurrentUser
from hdms.db.models import ItemMaster
from hdms.domain.revisions.service import FileIn, RevisionService
from hdms.domain.revisions.service import LineIn as LineInDomain

router = APIRouter(prefix="/items/{sku}/revisions", tags=["revisions"])

Approver = Annotated[Principal, Depends(require_roles("approver", "admin"))]
SettingsDep = Annotated[Settings, Depends(get_settings)]

IMMUTABLE: dict[int | str, dict[str, Any]] = {
    409: {"description": "CONFLICT / IMMUTABLE: не черновик, проверки REQ-LC-08, цикл"}
}


def content_disposition(file_name: str) -> str:
    """attachment с ASCII-fallback и filename* (RFC 5987): заголовки кодируются в latin-1."""
    name = file_name.rsplit("/", 1)[-1]
    ascii_name = name.encode("ascii", "replace").decode("ascii").replace('"', "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


def _service(
    sku: str, user: Principal, db: Session, settings: Settings
) -> tuple[RevisionService, ItemMaster]:
    svc = RevisionService(db, user, settings)
    return svc, svc.registry.get_item(sku)


@router.get("", operation_id="listRevisions", response_model=list[RevisionOut])
def list_revisions(sku: str, user: CurrentUser, db: Db, settings: SettingsDep) -> list[RevisionOut]:
    svc, item = _service(sku, user, db, settings)
    return [RevisionOut.of(r) for r in svc.list_revisions(item)]


@router.post(
    "",
    operation_id="createRevision",
    response_model=RevisionOut,
    status_code=status.HTTP_201_CREATED,
    responses={**COMMON_RESPONSES, 409: {"description": "CONFLICT: черновик уже существует"}},
)
def create_revision(
    sku: str, body: RevisionIn, user: Engineer, db: Db, settings: SettingsDep
) -> RevisionOut:
    svc, item = _service(sku, user, db, settings)
    row = svc.create_revision(item, change_note=body.change_note, notice_number=body.notice_number)
    db.commit()
    return RevisionOut.of(row)


@router.get("/{rev}", operation_id="getRevision", response_model=RevisionDetailOut)
def get_revision(
    sku: str, rev: str, user: CurrentUser, db: Db, settings: SettingsDep
) -> RevisionDetailOut:
    svc, item = _service(sku, user, db, settings)
    r = svc.get_revision(item, rev)
    return RevisionDetailOut(
        revision=RevisionOut.of(r),
        lines=[LineOut.of(ln) for ln in svc.lines(r)],
        files=[FileOut.of(f) for f in svc.files(r)],
    )


@router.delete(
    "/{rev}",
    operation_id="deleteDraft",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**COMMON_RESPONSES, **IMMUTABLE},
)
def delete_draft(sku: str, rev: str, user: Engineer, db: Db, settings: SettingsDep) -> None:
    svc, item = _service(sku, user, db, settings)
    svc.delete_draft(item, rev)
    db.commit()


@router.put(
    "/{rev}/lines",
    operation_id="replaceManualLines",
    response_model=list[LineOut],
    responses={**COMMON_RESPONSES, **IMMUTABLE},
)
def replace_lines(
    sku: str, rev: str, body: list[LineIn], user: Engineer, db: Db, settings: SettingsDep
) -> list[LineOut]:
    """Ручные позиции MANUAL черновика заменяются целиком, импорты сохраняются (REQ-IMP-04)."""
    svc, item = _service(sku, user, db, settings)
    r = svc.get_revision(item, rev)
    lines = [
        LineInDomain(
            child_sku=ln.child_sku,
            mpn=ln.mpn,
            quantity=ln.quantity,
            ref_des=ln.ref_des,
            note=ln.note,
        )
        for ln in body
    ]
    replaced = svc.replace_manual_lines(item, r, lines)
    db.commit()
    return [LineOut.of(out) for out in replaced]


@router.post(
    "/{rev}/approve",
    operation_id="approveRevision",
    response_model=RevisionOut,
    responses={**COMMON_RESPONSES, **IMMUTABLE},
)
def approve(
    sku: str, rev: str, body: ApproveIn, user: Approver, db: Db, settings: SettingsDep
) -> RevisionOut:
    svc, item = _service(sku, user, db, settings)
    row = svc.approve(
        item, svc.get_revision(item, rev), comment=body.comment, notice_number=body.notice_number
    )
    db.commit()
    return RevisionOut.of(row)


@router.get("/{rev}/files", operation_id="listFiles", response_model=list[FileOut])
def list_files(
    sku: str, rev: str, user: CurrentUser, db: Db, settings: SettingsDep
) -> list[FileOut]:
    svc, item = _service(sku, user, db, settings)
    r = svc.get_revision(item, rev)
    return [FileOut.of(f) for f in svc.files(r)]


@router.post(
    "/{rev}/files",
    operation_id="uploadFile",
    response_model=FileOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        **COMMON_RESPONSES,
        **IMMUTABLE,
        409: {"description": "CONFLICT: имя файла занято"},
        413: {"description": "Файл больше лимита"},
    },
)
def upload_file(
    sku: str,
    rev: str,
    user: Engineer,
    db: Db,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    file_role: Annotated[str, Form()] = "other",
    file_name: Annotated[str | None, Form()] = None,
) -> FileOut:
    svc, item = _service(sku, user, db, settings)
    r = svc.get_revision(item, rev)
    row = svc.add_file(
        item,
        r,
        FileIn(
            file_name=file_name or file.filename or "file", file_role=file_role, stream=file.file
        ),
    )
    db.commit()
    return FileOut.of(row)


@router.get("/{rev}/files/{file_id}", operation_id="downloadFile", response_class=StreamingResponse)
def download_file(
    sku: str, rev: str, file_id: int, user: CurrentUser, db: Db, settings: SettingsDep
) -> StreamingResponse:
    svc, item = _service(sku, user, db, settings)
    revision = svc.get_revision(item, rev)
    row = svc.get_file(file_id, revision)
    return StreamingResponse(
        svc.open_file(row),
        media_type="application/octet-stream",
        headers={"Content-Disposition": content_disposition(row.file_name)},
    )
