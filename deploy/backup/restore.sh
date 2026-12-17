#!/usr/bin/env bash
# Проверка процедуры восстановления (REQ-NF-05 «описана и проверена»): последний дамп
# разворачивается в scratch-базу hdms_restore_check, сверяются счётчики строк ключевых таблиц,
# зеркало файлов сверяется с бакетом (rclone check). Scratch-база удаляется.
# Полное восстановление после аварии — см. deploy/docs/ops.md.
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/backup}"
BUCKET="${HDMS_S3_BUCKET:-hdms-files}"
S3_REMOTE="${S3_REMOTE:-HDMS}"
SCRATCH="${SCRATCH_DB:-hdms_restore_check}"

log() { printf '[%s] %s\n' "$(date -Iseconds)" "$*"; }

latest="$(ls -1t "$BACKUP_DIR"/db/hdms-*.dump.gz 2>/dev/null | head -n1)"
if [[ -z "$latest" ]]; then
  log "нет дампов в $BACKUP_DIR/db — сначала backup.sh"
  exit 1
fi
log "восстанавливаем $latest → $SCRATCH"

dropdb --if-exists "$SCRATCH"
createdb "$SCRATCH"
gunzip -c "$latest" | pg_restore -d "$SCRATCH" --no-owner --no-privileges
# scratch-база создана от имени $PGUSER — таблицы принадлежат ему

log "сверка с рабочей базой (число строк должно совпадать):"
for t in app_user project item_group item_master item_revision revision_file structure_line product_line audit_log; do
  live="$(psql -Atqc "SELECT count(*) FROM $t" "$PGDATABASE")"
  restored="$(psql -Atqc "SELECT count(*) FROM $t" "$SCRATCH")"
  printf '  %-14s live=%-7s restored=%s\n' "$t" "$live" "$restored"
  [[ "$live" == "$restored" ]] || { log "РАСХОЖДЕНИЕ в $t"; dropdb "$SCRATCH"; exit 1; }
done
dropdb "$SCRATCH"
log "БД: ok"

log "rclone check $S3_REMOTE:$BUCKET ↔ $BACKUP_DIR/files"
rclone check "$S3_REMOTE:$BUCKET" "$BACKUP_DIR/files" --one-way
log "файлы: ok"
log "restore-test пройден"
