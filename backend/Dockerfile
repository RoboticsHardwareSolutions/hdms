# Контекст сборки — корень репозитория (см. backend/Dockerfile.dockerignore).
FROM ghcr.io/astral-sh/uv:0.12.3 AS uv

FROM python:3.12-slim-trixie AS build
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_PREFERENCE=system \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Слой зависимостей отдельно от кода — пересобирается только при изменении lock-файла
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
COPY backend/alembic.ini ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.12-slim-trixie
ENV PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    HDMS_STORAGE_LOCAL_ROOT=/var/lib/hdms/files
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 hdms \
 && useradd --uid 10001 --gid hdms --home-dir /app --shell /usr/sbin/nologin hdms \
 && mkdir -p /var/lib/hdms/files \
 && chown -R hdms:hdms /var/lib/hdms
WORKDIR /app
COPY --from=build --chown=hdms:hdms /app /app
COPY --chmod=755 deploy/backend/entrypoint.sh /entrypoint.sh
USER hdms
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["/entrypoint.sh"]
# Одна реплика: миграции идут в entrypoint; --proxy-headers — за Caddy
CMD ["uvicorn", "hdms.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
