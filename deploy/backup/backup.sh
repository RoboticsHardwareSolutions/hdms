#!/usr/bin/env bash
# Ежедневная копия (REQ-NF-05): дамп PostgreSQL (pg_dump -Fc, gzip) и зеркало бакета файлов
# из S3 в $BACKUP_DIR. Хранение дампов — RETENTION_DAYS (по умолчанию 30).
# Переменные: PGHOST PGUSER PGPASSWORD PGDATABASE BACKUP_DIR RETENTION_DAYS HDMS_S3_BUCKET,
# RCLONE_CONFIG_HDMS_* (remote с именем HDMS). Пишем атомарно: .tmp → mv.
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/backup}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
BUCKET="${HDMS_S3_BUCKET:-hdms-files}"
S3_REMOTE="${S3_REMOTE:-HDMS}"

log() { printf '[%s] %s\n' "$(date -Iseconds)" "$*"; }

mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/files"

stamp="$(date +%F)"
target="$BACKUP_DIR/db/hdms-$stamp.dump.gz"
log "pg_dump $PGDATABASE → $target"
pg_dump -Fc | gzip -9 > "$target.tmp"
mv "$target.tmp" "$target"
log "дамп: $(du -h "$target" | cut -f1)"

log "rclone sync $S3_REMOTE:$BUCKET → $BACKUP_DIR/files"
rclone sync "$S3_REMOTE:$BUCKET" "$BACKUP_DIR/files" --transfers 4 --checkers 8

log "rotate: удаляем дампы старше $RETENTION_DAYS дней"
find "$BACKUP_DIR/db" -name 'hdms-*.dump.gz' -mtime +"$RETENTION_DAYS" -delete

log "done: $(find "$BACKUP_DIR/db" -name 'hdms-*.dump.gz' | wc -l) дампов, files: $(du -sh "$BACKUP_DIR/files" | cut -f1)"
