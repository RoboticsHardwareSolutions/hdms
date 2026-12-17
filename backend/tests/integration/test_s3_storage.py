"""S3-хранилище против настоящего RustFS (compose.dev: localhost:9000; CI — сервис s3)."""

from __future__ import annotations

import io
import os

import pytest

from hdms.core.config import Settings
from hdms.services.storage import S3Storage, TooLargeError, key_for_sha256

pytestmark = [pytest.mark.integration, pytest.mark.s3]


def _settings() -> Settings:
    return Settings(
        env="test",
        token_pepper="p",
        storage_backend="s3",
        s3_endpoint_url=os.environ.get("HDMS_S3_ENDPOINT_URL", "http://localhost:9000"),
        s3_access_key=os.environ.get("HDMS_S3_ACCESS_KEY", "rustfsadmin"),
        s3_secret_key=os.environ.get("HDMS_S3_SECRET_KEY", "rustfsadmin"),
        s3_bucket=os.environ.get("HDMS_S3_BUCKET", "hdms-test"),
        _env_file=None,
    )


def test_s3_put_exists_open_delete_with_content_dedup() -> None:
    settings = _settings()
    storage = S3Storage(settings)
    try:
        storage.client.head_bucket(Bucket=settings.s3_bucket)
    except Exception:
        storage.client.create_bucket(Bucket=settings.s3_bucket)
    a = storage.put(io.BytesIO(b"hello hdms"), limit_bytes=10_000)
    b = storage.put(io.BytesIO(b"hello hdms"), limit_bytes=10_000)
    assert a.key == b.key == key_for_sha256(a.sha256)
    assert storage.exists(a.key)
    with storage.open(a.key) as body:
        assert body.read() == b"hello hdms"
    storage.delete(a.key)
    assert not storage.exists(a.key)
    with pytest.raises(TooLargeError):
        storage.put(io.BytesIO(b"x" * 11), limit_bytes=10)
