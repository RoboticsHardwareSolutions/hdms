# Эксплуатация HDMS на Mac mini (prod)

Один хост, Docker Compose, arm64. Сервисы: `caddy` (SPA + прокси), `backend`, `postgres`, `s3` (RustFS),
`s3-init`, `openldap`, `backup`. Все данные — named volumes; бэкапы — в папку на хосте, которую уносит Time Machine.

## 1. Подготовка mini (один раз)

1. **Docker.** Docker Desktop: Settings → General → *Start Docker Desktop when you sign in*. На macOS демон
   не стартует до входа пользователя: включите автоматический вход (System Settings → Users & Groups) или
   используйте Colima (`brew install colima docker docker-compose; brew services start colima` — без GUI) /
   OrbStack. Проверка: после перезагрузки `docker info` отвечает без ручных действий.
2. **git и deploy-ключ** (mini читает репозиторий, писать не может):
   ```sh
   ssh-keygen -t ed25519 -f ~/.ssh/hdms_deploy -C "hdms-deploy"
   # публичный ключ → GitHub → RoboticsHardwareSolutions/hdms → Settings → Deploy keys (read-only)
   cat >> ~/.ssh/config <<'EOF'
   Host github.com
       IdentityFile ~/.ssh/hdms_deploy
       IdentitiesOnly yes
   EOF
   ```
3. **Checkout и .env** — с dev-Mac:
   ```sh
   task prod:bootstrap        # ssh: mkdir ~/hdms, git clone, .env из deploy/.env.prod.example (chmod 600)
   ssh mini 'vim ~/hdms/.env' # заполнить все CHANGE_ME
   ```
   Хеши LDAP: `docker run --rm osixia/openldap:2.6.15 run -- openldap-ctl password hash '<пароль>'`
   (на Mac есть `/usr/sbin/slappasswd -h '{SSHA}' -s '<пароль>'`). Пароли — URL-безопасные (`openssl rand -hex 16`).
   `BACKUP_HOST_DIR` — папка на mini внутри домашнего каталога (Time Machine), например `/Users/<user>/HDMS-backup`.
4. **LDIF bootstrap** выполняется один раз при пустых volume: `deploy/openldap/ldif-prod/` создаст группы ролей
   и первого админа `admin1` с паролем из `LDAP_BOOTSTRAP_ADMIN_PASSWORD_HASHED`. Поэтому хеш должен быть в `.env`
   **до** первого запуска. Изменить LDIF позже — только через `ldapmodify` (см. `deploy/openldap/README.md`).

## 2. Деплой

```sh
task deploy:dry-run          # какие коммиты приедут + валидация compose и .env
task deploy                  # origin/main
task deploy REF=v1.2.0       # тег или коммит
task ops:prod:ps             # статус
task logs:prod
```
`deploy` делает `git checkout --detach REF && docker compose up -d --build`: образы собираются на mini (arm64,
нативно), backend при старте применяет миграции (`pg_advisory_lock` — гонки нет), Caddy пересобирается вместе со SPA.
Откат — `task deploy REF=<предыдущий тег>`; откат схемы ниже уже применённой миграции — вручную (`alembic downgrade`).

Без deploy-ключа: `task deploy:archive` — `git archive REF` по ssh, `.env` сохраняется.

Проверка после деплоя: `http://<mini>/` (SPA), `http://<mini>/healthz`, `http://<mini>/docs`,
`curl -H "Authorization: Bearer <аварийный админ>" http://<mini>/api/v1/auth/me`.

## 3. Бэкапы и восстановление (REQ-NF-05)

Ежедневно 02:00 (`TZ` в `.env`) сервис `backup`: `pg_dump -Fc | gzip` → `~/HDMS-backup/db/hdms-ГГГГ-ММ-ДД.dump.gz`,
зеркало бакета файлов → `~/HDMS-backup/files`, дампы старше 30 дней удаляются. Лог — `task logs:prod`.
Time Machine забирает папку `HDMS-backup` целиком.

Внепланово: `task backup-now`. Проверка процедуры: `task restore-test` (на dev) — `restore.sh` разворачивает
последний дамп в scratch-БД и сверяет число строк ключевых таблиц и файлы (`rclone check`).

Восстановление после аварии (на mini, из каталога `~/hdms`):
```sh
docker compose -f deploy/compose.prod.yml --env-file .env stop backend
gunzip -c ~/HDMS-backup/db/hdms-<дата>.dump.gz | docker compose -f deploy/compose.prod.yml --env-file .env exec -T postgres \
  pg_restore --clean --if-exists --no-owner -d hdms -U hdms
docker compose -f deploy/compose.prod.yml --env-file .env run --rm backup \
  rclone sync /backup/files HDMS:${HDMS_S3_BUCKET:-hdms-files}
docker compose -f deploy/compose.prod.yml --env-file .env up -d backend
curl http://localhost/readyz
```
LDAP не входит в REQ-NF-05: перед изменениями каталога — `docker compose … exec openldap openldap-ctl backup <имя>`
(LDIF в volume `ldap_backups`).

## 4. HTTPS на своём wildcard-сертификате

Сейчас `HDMS_SITE_ADDRESS=http://…` — чистый HTTP. Для перехода:

1. Положить `fullchain.pem` и `privkey.pem` в `HDMS_CERTS_DIR` на mini (по умолчанию `~/hdms/certs/`, chmod 600, вне git);
   имя из сертификата должно резолвиться на mini в LAN (DNS роутера или hosts на клиентах).
2. `deploy/caddy/tls/custom.conf` (файл в `.gitignore`, шаблон — `custom.conf.example`):
   ```
   tls /certs/fullchain.pem /certs/privkey.pem
   ```
3. В `.env`: `HDMS_SITE_ADDRESS=https://<имя>`; `task deploy`. Caddy сам включит редирект 80 → 443.
4. После продления сертификата — заменить файлы и
   `docker compose -f deploy/compose.prod.yml --env-file .env exec caddy caddy reload --config /etc/caddy/Caddyfile`.
5. HSTS (`Strict-Transport-Security`) — включать в `Caddyfile` только когда все клиенты перешли на HTTPS.

Одновременно можно включить StartTLS для LDAP: `OPENLDAP_BOOTSTRAP_TLS=true` и сертификаты в
`/container/services/openldap/assets/certs/{tls.crt,tls.key,ca.crt}` (SAN `openldap`), CA — в backend
(`HDMS_LDAP_CA_CERT`, `HDMS_LDAP_USE_STARTTLS=true`). Внутри одного хоста это опционально (решение Q13).

## 5. Типовые операции

| Что                       | Как                                                                                                 |
|---------------------------|------------------------------------------------------------------------------------------------------|
| Статус сервисов           | `task ops:prod:ps`                                                                                   |
| Логи backend              | `ssh mini 'cd ~/hdms && docker compose -f deploy/compose.prod.yml --env-file .env logs -f backend'`  |
| Текущая версия схемы      | `… exec -T backend alembic current`                                                                  |
| Создать/пополнить LDAP    | `deploy/openldap/README.md`                                                                          |
| Консоль RustFS            | только внутри сети compose; при необходимости `ssh -L 9001:mini:9001` недоступен — порт не опубликован |
| Админ-проверка LDAP       | `ssh -L 1636:localhost:1636 mini`, затем `ldapwhoami -x -H ldaps://localhost:1636 -D cn=admin,dc=hdms,dc=local -w …` |
| Обновить образы (postgres/rustfs/openldap) | поменять теги в `compose.prod.yml`, `task deploy` —_named volumes сохраняют данные        |

## 6. Если что-то не так

- `backend` не стартует и в логах миграция — схема несовместима с кодом: смотреть `alembic current` и историю,
  откатить `task deploy REF=<старый тег>`.
- `caddy` unhealthy: `curl http://mini/healthz` — если backend healthy, смотреть `Caddyfile`/`HDMS_SITE_ADDRESS`.
- `openldap` unhealthy после смены LDIF: bootstrap идёт только на пустых volume — либо `ldapmodify`, либо
  (dev) `task dev:reset`.
- Бэкапы не появились: `BACKUP_HOST_DIR` существует и доступен пользователю Docker; `task logs:prod backup`.
