"""Хранилище файлов (REQ-NF-02): абстракция local / S3. Каркас содержит только гарантию бакета.

Реализации сохранения с дедупликацией по SHA-256 появляются в MVP-1 (domain/files):
ключ объекта выводится из хеша содержимого, поэтому повторная загрузка не дублирует данные.
"""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import boto3
from botocore.exceptions import ClientError

from hdms.core.config import Settings, get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

log = logging.getLogger(__name__)


def s3_client(settings: Settings) -> S3Client:
    """boto3-клиент для любого S3-совместимого сервиса (RustFS, MinIO, AWS S3)."""
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
    )


def ensure_bucket(settings: Settings) -> str:
    """Создаёт бакет, если его нет. Вызывается one-shot-сервисом ``s3-init`` при старте compose."""
    client = s3_client(settings)
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code not in {"404", "NoSuchBucket", "NotFound"}:
            raise
        client.create_bucket(Bucket=settings.s3_bucket)
        log.info("Создан бакет %s в %s", settings.s3_bucket, settings.s3_endpoint_url)
    else:
        log.info("Бакет %s существует", settings.s3_bucket)
    return settings.s3_bucket


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] != "ensure-bucket":
        print("использование: python -m hdms.core.storage ensure-bucket", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ensure_bucket(get_settings())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
