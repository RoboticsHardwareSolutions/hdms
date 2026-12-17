"""Настройки приложения (REQ-NF-01…08).

Все переменные имеют префикс ``HDMS_`` и читаются из окружения; в dev дополнительно
подхватывается корневой ``.env`` репозитория. Значения секретов никогда не логируются —
для вывода используйте :meth:`Settings.public_dict`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Role = Literal["reader", "engineer", "approver", "admin"]

#: Поля, которые нельзя выводить в логи и API.
SECRET_FIELDS: frozenset[str] = frozenset(
    {
        "database_url",
        "s3_secret_key",
        "ldap_bind_password",
        "token_pepper",
        "emergency_admin_password",
        "git_tokens_json",
    }
)

_MIN_PROD_SECRET_LEN = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HDMS_",
        env_file=("../.env", ".env"),
        extra="ignore",
        frozen=True,
    )

    # --- приложение ---------------------------------------------------------
    env: Literal["local", "test", "prod"] = "local"
    log_level: str = "INFO"
    log_json: bool = False
    docs_enabled: bool = True
    # из env/.env — через запятую (HDMS_CORS_ORIGINS=http://a,http://b), а не JSON
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    ui_timezone: str = "Europe/Moscow"

    # --- PostgreSQL ---------------------------------------------------------
    database_url: str = "postgresql+psycopg://hdms:hdms@localhost:5433/hdms"
    db_pool_size: int = 5

    # --- хранилище файлов (REQ-NF-02) -----------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: Path = Path("./var/files")
    max_upload_mb: int = 500
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "hdms-files"
    s3_region: str = "us-east-1"

    # --- OpenLDAP (REQ-ROLE-03, REQ-NF-03) — используется с MVP-1 -----------
    ldap_url: str = ""
    ldap_base_dn: str = ""
    ldap_bind_dn: str = ""
    ldap_bind_password: str = ""
    ldap_use_starttls: bool = False
    ldap_ca_cert: Path | None = None

    # --- токены и аварийный админ (REQ-ROLE-02, 03) -------------------------
    token_pepper: str = "dev-pepper-change-me"
    session_ttl_hours: int = 12
    cookie_secure: bool = False  # True — только когда сервис за HTTPS
    emergency_admin_login: str = "admin"
    emergency_admin_password: str = ""
    emergency_admin_roles: Annotated[tuple[Role, ...], NoDecode] = ("admin",)

    # --- git-репозитории схем и плат (REQ-NF-08): хост → read-only токен ----
    git_tokens_json: dict[str, str] = Field(default_factory=dict)

    @field_validator("cors_origins", "emergency_admin_roles", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """pydantic-settings читает сложные типы из env как JSON; для этих полей — через запятую."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("ldap_ca_cert", mode="before")
    @classmethod
    def _empty_path_is_none(cls, value: object) -> object:
        # пустое значение в .env («HDMS_LDAP_CA_CERT=») — это «не задано», а не Path("")
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _validate_prod_secrets(self) -> Settings:
        if self.env == "prod":
            if len(self.token_pepper) < _MIN_PROD_SECRET_LEN:
                raise ValueError(
                    "HDMS_TOKEN_PEPPER в prod должен быть не короче "
                    f"{_MIN_PROD_SECRET_LEN} символов"
                )
            if not self.emergency_admin_password:
                raise ValueError("HDMS_EMERGENCY_ADMIN_PASSWORD обязателен в prod")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def public_dict(self) -> dict[str, Any]:
        """Словарь настроек с замаскированными секретами — для логирования при старте."""
        data = self.model_dump(mode="json")
        for key in SECRET_FIELDS:
            if data.get(key):
                data[key] = "***"
        return data


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Синглтон настроек для процесса. В тестах переопределяется через dependency_overrides."""
    return Settings()
