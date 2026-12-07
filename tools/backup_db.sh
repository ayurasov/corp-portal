#!/usr/bin/env bash
# Резервная копия БД стенда.
#
# Копия кладётся в постоянное место, а не во временный каталог: после
# перезагрузки хоста /tmp очищается, и копия вместе с ним пропадала.
#
# Использование:
#   tools/backup_db.sh                      # в ~/backups/corp-portal
#   CP_BACKUP_DIR=/mnt/nas/cp tools/backup_db.sh
#   KEEP=30 tools/backup_db.sh              # хранить 30 последних копий
set -euo pipefail

cd "$(dirname "$0")/.."

DEST="${CP_BACKUP_DIR:-$HOME/backups/corp-portal}"
KEEP="${KEEP:-10}"
DB_USER="${CP_DB_USER:-corp_portal}"
DB_NAME="${CP_DB_NAME:-corp_portal}"

mkdir -p "$DEST"
STAMP="$(date +%Y%m%d_%H%M)"
OUT="$DEST/backup_${STAMP}.sql"

# pg_dump идёт через контейнер, сжатие — на хосте, чтобы не гонять дамп по сети дважды.
docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" > "$OUT"
gzip -f "$OUT"

SIZE="$(du -h "${OUT}.gz" | cut -f1)"
echo "OK: ${OUT}.gz (${SIZE})"

# Старые копии удаляем, оставляя KEEP последних.
ls -1t "$DEST"/backup_*.sql.gz 2>/dev/null | tail -n "+$((KEEP + 1))" | while read -r old; do
  echo "удаляю старую копию: $old"
  rm -f "$old"
done
