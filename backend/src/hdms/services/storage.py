"""Хранилище файлов (REQ-NF-02): абстракция local (диск) / s3 (S3-совместимый сервис).

Объекты адресуются ключом, выведенным из SHA-256 содержимого (``sha256/ab/<hex>``),
поэтому повторная
загрузка того же содержимого не дублирует данные; ``exists`` проверяет ключ до записи.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Protocol

from botocore.exceptions import ClientError

from hdms.core.config import Settings
from hdms.core.storage import s3_client


@dataclass(frozen=True)
class StoredObject:
    key: str
    sha256: str
    size_bytes: int


class Storage(Protocol):
    def put(self, stream: BinaryIO, *, limit_bytes: int) -> StoredObject: ...
    def exists(self, key: str) -> bool: ...
    def open(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...


def key_for_sha256(digest_hex: str) -> str:
    return f"sha256/{digest_hex[:2]}/{digest_hex}"


class TooLargeError(Exception):
    """Превышён лимит размера файла (по умолчанию 500 МБ, REQ-NF-02)."""


def _hash_stream(
    stream: BinaryIO, limit_bytes: int, chunk: int = 4 * 1024 * 1024
) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    while True:
        part = stream.read(chunk)
        if not part:
            break
        size += len(part)
        if size > limit_bytes:
            raise TooLargeError(f"Файл больше {limit_bytes // (1024 * 1024)} МБ")
        h.update(part)
    return h.hexdigest(), size


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError(f"Недопустимый ключ хранилища: {key}")
        return path

    def put(self, stream: BinaryIO, *, limit_bytes: int) -> StoredObject:
        stream.seek(0)
        digest, size = _hash_stream(stream, limit_bytes)
        key = key_for_sha256(digest)
        target = self._path(key)
        if not target.exists():  # дедупликация: содержимое уже лежит
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            stream.seek(0)
            with tmp.open("wb") as fh:
                while part := stream.read(4 * 1024 * 1024):
                    fh.write(part)
            os.replace(tmp, target)
        return StoredObject(key=key, sha256=digest, size_bytes=size)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3Storage:
    def __init__(self, settings: Settings) -> None:
        self.client: Any = s3_client(settings)
        self.bucket = settings.s3_bucket

    def put(self, stream: BinaryIO, *, limit_bytes: int) -> StoredObject:
        stream.seek(0)
        digest, size = _hash_stream(stream, limit_bytes)
        key = key_for_sha256(digest)
        if not self.exists(key):
            stream.seek(0)
            self.client.upload_fileobj(stream, self.bucket, key)
        return StoredObject(key=key, sha256=digest, size_bytes=size)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if str(exc.response.get("Error", {}).get("Code")) in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise
        return True

    def open(self, key: str) -> BinaryIO:
        body: BinaryIO = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
        return body

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


def get_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "s3":
        return S3Storage(settings)
    return LocalStorage(settings.storage_local_root)
