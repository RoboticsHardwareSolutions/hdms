# HDMS

Модуль управления электронной структурой изделия (ЭСИ / BOM): реестр артикулов `xxY.zz.nnnnn`, ревизии,
импорт составов из КОМПАС-3D / QElectroTech / Altium, 150% → 100% BOM, роли по группам OpenLDAP.
ТЗ — [`mclguide/REQ.md`](../REQ.md); документация по работе с системой — в репозитории `mclguide`.

Монорепо:

| Каталог     | Что                                                                                              |
|-------------|---------------------------------------------------------------------------------------------------|
| `backend/`  | Python 3.12, FastAPI, SQLAlchemy 2 + psycopg 3, Alembic (миграции внутри пакета), `uv`            |
| `frontend/` | Vue 3 + TypeScript, Element Plus, vue-i18n (ru/en), Vite; клиент API генерируется из OpenAPI       |
| `deploy/`   | `compose.dev.yml` / `compose.prod.yml`, Caddy, OpenLDAP, бэкапы, [docs/ops.md](deploy/docs/ops.md) |
| `tools/kompas_export/` | Скрипт выгрузки из КОМПАС-3D (Приложение B ТЗ) — работает в Windows VM с КОМПАС       |
| `.run/`     | Run configurations JetBrains (Backend, Frontend, Tests, Migrate, Deploy)                           |

Раннер команд — [go-task](https://taskfile.dev): `task --list`.

## Требования (dev-Mac, arm64)

- `uv` (Python 3.12 скачает сам), Docker Desktop (или OrbStack/Colima), `go-task` (`brew install go-task`);
- **Node 22 LTS**: `nvm install 22 && nvm alias default 22` (или `brew install node@22` + PATH).
  На Node 20 фронтенд-задачи останавливаются с подсказкой (Vitest 5 требует Node 22).

## Быстрый старт

```sh
task setup            # uv sync, npm ci, .env из .env.example
task dev:up           # postgres :5433, RustFS :9000 (консоль :9001), OpenLDAP :1389
task migrate          # alembic upgrade head — схема Приложения A ТЗ
task seed             # аварийный админ, проект GA и группы (§14)
task dev              # backend http://0.0.0.0:8000 (/docs) + frontend http://localhost:5173
```

Токен аварийного админа для Swagger — `HDMS_EMERGENCY_ADMIN_PASSWORD` из `.env` (dev: `admin`).

Пользователи — в OpenLDAP: `task ops:ldap:add-user LOGIN=ivanov FULL_NAME='Иван Иванов' ROLE=engineer`
(пароль генерируется и печатается один раз; ROLE — reader|engineer|approver|admin). Для prod добавьте `COMPOSE='docker compose -f deploy/compose.prod.yml --env-file .env'`.

Проверки: `task lint`, `task typecheck`, `task test` (unit), `task test:integration` (нужен `task dev:up`),
`task openapi` (экспорт `frontend/openapi.json` → `schema.d.ts`; оба файла коммитятся),
`task build` (Docker-образы backend, caddy+SPA, backup), `task restore-test` (бэкап → восстановление в scratch-БД).

## КОМПАС-3D через Parallels

Скрипт живёт в `tools/kompas_export/`; COM-обёртки — только в `api.py`, вся логика обхода (`collect.py`)
тестируется на Mac по `FakePart` (`task kompas:test`). В Windows VM с КОМПАС: `uv sync` там же (venv — Windows-ный),
файлы — через Parallels Shared Folders (`\\Mac\Home`, диск `Z:`): правим на Mac, запускаем в VM

```powershell
set PLM_API_URL=http://10.211.55.2:8000/api/v1/import   # Mac = шлюз Parallels Shared Network (ipconfig)
set PLM_TOKEN=admin
uv run python -m hdms_kompas_export --dry-run --out payload.json   # KOMPAS открыт на сборке .a3d
uv run python -m hdms_kompas_export                       # dry-run отчёт сервера, затем вопрос про apply
```

Полученный `payload.json` сохраняется как фикстура `backend/tests/fixtures/import/kompas_*.json` — контракт
скрипт ↔ API для тестов сервера без КОМПАС. «Золотая» сборка для проверки — `tools/kompas_export/tests/golden/`.

## Прод (Mac mini)

`task prod:bootstrap` (checkout по deploy-ключу, `.env` из шаблона) → заполнить `.env` → `task deploy [REF=v1.2.0]`.
Бэкапы — ежедневно в `~/HDMS-backup` (Time Machine уносит папку), проверка восстановления — `task restore-test`.
HTTPS пока выключен; wildcard-сертификат подключается одним файлом `deploy/caddy/tls/custom.conf`.
Подробно — [deploy/docs/ops.md](deploy/docs/ops.md).

## Правила

- PR в `main`, без прямых пушей; CI — `.github/workflows/ci.yml`.
- Миграции — ручные (`task backend:revision m="…"`); `alembic revision --autogenerate` запрещён, пока нет ORM-моделей.
- Секреты — только в `.env` (chmod 600), никогда в git.
- ТЗ — источник правды: изменения форматов/требований сначала в `mclguide/REQ.md`, затем в код.
