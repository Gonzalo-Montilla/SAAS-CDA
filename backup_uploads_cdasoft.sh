#!/usr/bin/env bash
set -euo pipefail

# Copia semanal de archivos que el dump SQL no incluye:
# documentos, logos y fotos de recepción.
#
#   KEEP_LAST=2 /var/www/cdasoft/repo/backup_uploads_cdasoft.sh

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
LOG_DIR="$PROJECT_ROOT/logs"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/cdasoft}"
KEEP_LAST="${KEEP_LAST:-2}"
MIN_FREE_GB="${MIN_FREE_GB:-20}"

mkdir -p "$BACKUP_DIR" "$LOG_DIR"
LOG_FILE="$LOG_DIR/uploads_backup.log"

avail_kb="$(df -Pk "$BACKUP_DIR" | awk 'NR==2 { print $4 }')"
avail_gb=$((avail_kb / 1024 / 1024))
if [[ "$avail_gb" -lt "$MIN_FREE_GB" ]]; then
  echo "[ERROR] Espacio libre ${avail_gb}G < ${MIN_FREE_GB}G. No se escribe el tar."
  echo "[ERROR] $(date -u +"%Y-%m-%dT%H:%M:%SZ") espacio ${avail_gb}G < ${MIN_FREE_GB}G" >> "$LOG_FILE"
  exit 1
fi

stamp="$(date -u +"%Y%m%d")"
out="$BACKUP_DIR/uploads_${stamp}.tar.gz"

cleanup_parcial() {
  if [[ -f "$out" ]]; then
    rm -f "$out"
  fi
}
trap cleanup_parcial EXIT

{
  echo "======================================================"
  echo "[UPLOADS] $(date -u +"%Y-%m-%dT%H:%M:%SZ") espacio=${avail_gb}G"
  tar -czf "$out" -C "$BACKEND_DIR" private_uploads uploads
  echo "[OK] $out ($(du -h "$out" | cut -f1))"
  deleted=0
  while IFS= read -r old; do
    [[ -n "$old" ]] || continue
    rm -f "$old"
    deleted=$((deleted + 1))
    echo "[RETENTION] borrado $old"
  done < <(ls -1t "$BACKUP_DIR"/uploads_*.tar.gz 2>/dev/null | tail -n +"$((KEEP_LAST + 1))")
  echo "[RETENTION] keep_last=${KEEP_LAST} eliminados=${deleted}"
} >> "$LOG_FILE" 2>&1

trap - EXIT
echo "[OK] Copia de archivos: $out"
