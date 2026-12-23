#!/usr/bin/env bash
set -euo pipefail

# Respaldo comprimido de la base CDASOFT usando DATABASE_URL del backend/.env
# Requiere: cliente PostgreSQL (pg_dump) en el PATH.
#
# Uso manual:
#   chmod +x /var/www/cdasoft/repo/backup_postgres_cdasoft.sh
#   /var/www/cdasoft/repo/backup_postgres_cdasoft.sh
#
# Carpeta de salida (opcional):
#   BACKUP_DIR=/ruta/custom /var/www/cdasoft/repo/backup_postgres_cdasoft.sh
# Retención: KEEP_LAST=2 en este VPS.
# Antes de escribir el dump nuevo se deja KEEP_LAST-1 copias, para no pedir
# sitio para KEEP_LAST+1 archivos. Nunca se borra la última copia buena.
# MIN_FREE_GB: si aun así hay menos espacio libre, no escribe el dump.

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
LOG_DIR="$PROJECT_ROOT/logs"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/cdasoft}"

mkdir -p "$BACKUP_DIR" "$LOG_DIR"

if [[ -x "$BACKEND_DIR/venv/bin/python" ]]; then
  PY="$BACKEND_DIR/venv/bin/python"
elif [[ -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  PY="$BACKEND_DIR/.venv/bin/python"
else
  echo "[ERROR] No hay venv en $BACKEND_DIR/venv ni .venv"
  exit 1
fi

if ! command -v pg_dump >/dev/null 2>&1; then
  echo "[ERROR] pg_dump no encontrado. En Ubuntu: sudo apt install -y postgresql-client"
  exit 1
fi

cd "$BACKEND_DIR"
DBURL="$("$PY" -c "
from pathlib import Path
from dotenv import load_dotenv
import os
load_dotenv(Path('.env'))
u = os.environ.get('DATABASE_URL', '').strip()
print(u)
")"

if [[ -z "$DBURL" ]]; then
  echo "[ERROR] DATABASE_URL vacío en $BACKEND_DIR/.env"
  exit 1
fi

stamp="$(date -u +"%Y%m%d_%H%M%SZ")"
out="$BACKUP_DIR/cdasoft_${stamp}.sql.gz"
KEEP_LAST="${KEEP_LAST:-2}"
MIN_FREE_GB="${MIN_FREE_GB:-40}"
LOG_FILE="$LOG_DIR/pg_backup.log"

log() {
  echo "$1" >> "$LOG_FILE"
}

free_gb() {
  local avail_kb
  avail_kb="$(df -Pk "$BACKUP_DIR" | awk 'NR==2 { print $4 }')"
  echo $((avail_kb / 1024 / 1024))
}

list_dumps() {
  ls -1t "$BACKUP_DIR"/cdasoft_*.sql.gz 2>/dev/null || true
}

delete_older_than() {
  local keep="$1"
  local deleted=0
  local old
  while IFS= read -r old; do
    [[ -n "$old" ]] || continue
    rm -f "$old"
    deleted=$((deleted + 1))
    log "[RETENTION] borrado $old"
  done < <(list_dumps | tail -n +"$((keep + 1))")
  echo "$deleted"
}

{
  echo "======================================================"
  echo "[BACKUP] $(date -u +"%Y-%m-%dT%H:%M:%SZ")"
} >> "$LOG_FILE"

# Si la copia más nueva está sana, deja KEEP_LAST-1 antes de escribir.
# Así el pico es KEEP_LAST archivos, no KEEP_LAST+1.
newest="$(list_dumps | head -n 1 || true)"
keep_before="$KEEP_LAST"
if [[ "$KEEP_LAST" -gt 1 ]]; then
  keep_before=$((KEEP_LAST - 1))
fi
if [[ -n "$newest" ]] && gzip -t "$newest" 2>/dev/null; then
  deleted_before="$(delete_older_than "$keep_before")"
  log "[BACKUP] pre_retention keep=${keep_before} eliminados=${deleted_before} newest_ok=$newest"
else
  log "[BACKUP] no se borra nada antes: no hay dump nuevo sano"
fi

avail_gb="$(free_gb)"
if [[ "$avail_gb" -lt "$MIN_FREE_GB" ]]; then
  echo "[ERROR] Espacio libre ${avail_gb}G < ${MIN_FREE_GB}G. No se escribe el dump."
  log "[ERROR] Espacio libre ${avail_gb}G < ${MIN_FREE_GB}G. Dump omitido."
  exit 1
fi

cleanup_parcial() {
  if [[ -f "$out" ]]; then
    rm -f "$out"
  fi
}
trap cleanup_parcial EXIT

{
  echo "[BACKUP] espacio_libre=${avail_gb}G min_free=${MIN_FREE_GB}G keep_last=${KEEP_LAST}"
  pg_dump "$DBURL" | gzip -9 > "$out"
  gzip -t "$out"
  echo "[OK] $out ($(du -h "$out" | cut -f1))"
  deleted_after="$(delete_older_than "$KEEP_LAST")"
  echo "[RETENTION] keep_last=${KEEP_LAST} eliminados=${deleted_after} en $BACKUP_DIR"
} >> "$LOG_FILE" 2>&1

trap - EXIT
echo "[OK] Respaldo guardado: $out (detalle en $LOG_FILE)"
