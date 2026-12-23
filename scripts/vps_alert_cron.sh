#!/usr/bin/env bash
# Cron ligero: corre vps_health_check.sh; si falla, append a log de alerta
# y avisa por correo (ALERT_EMAIL) y/o webhook.
#
# Crontab (cada 5 min):
#   */5 * * * * /var/www/cdasoft/repo/scripts/vps_alert_cron.sh >> /var/www/cdasoft/repo/logs/vps_alert_cron.log 2>&1
#
# En backend/.env:
#   ALERT_EMAIL=correo-que-si-lees@...
# Opcional:
#   ALERT_WEBHOOK_URL=https://hooks.slack.com/...

set -u

REPO_ROOT="${REPO_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
LOG_DIR="$REPO_ROOT/logs"
ALERT_FILE="${ALERT_FILE:-$LOG_DIR/vps_alerts.log}"
HEALTH_SCRIPT="$REPO_ROOT/scripts/vps_health_check.sh"
BACKEND_DIR="$REPO_ROOT/backend"
STAMP_FILE="$LOG_DIR/vps_alert_last_email"
COOLDOWN_SEC="${ALERT_COOLDOWN_SEC:-3600}"

mkdir -p "$LOG_DIR"

ts="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
out_file="$(mktemp)"
trap 'rm -f "$out_file"' EXIT

set +e
STRICT_PUBLIC="${STRICT_PUBLIC:-1}" "$HEALTH_SCRIPT" >"$out_file" 2>&1
rc=$?
set -e

if [[ "$rc" -eq 0 ]]; then
  echo "[$ts] health OK"
  exit 0
fi

{
  echo "======================================================"
  echo "[ALERT] $ts exit=$rc"
  cat "$out_file"
  echo
} >> "$ALERT_FILE"

echo "[$ts] HEALTH FAIL — append $ALERT_FILE" >&2

now="$(date +%s)"
last=0
if [[ -f "$STAMP_FILE" ]]; then
  last="$(cat "$STAMP_FILE" 2>/dev/null || echo 0)"
fi
should_notify=1
if [[ "$last" =~ ^[0-9]+$ ]] && [[ $((now - last)) -lt "$COOLDOWN_SEC" ]]; then
  should_notify=0
  echo "[$ts] aviso en cooldown (${COOLDOWN_SEC}s)"
fi

if [[ "$should_notify" -eq 1 ]]; then
  snippet="$(head -c 1500 "$out_file")"
  if [[ -x "$BACKEND_DIR/venv/bin/python" ]]; then
    PY="$BACKEND_DIR/venv/bin/python"
  elif [[ -x "$BACKEND_DIR/.venv/bin/python" ]]; then
    PY="$BACKEND_DIR/.venv/bin/python"
  else
    PY=""
  fi
  if [[ -n "$PY" ]]; then
    printf '%s\n' "$snippet" | ALERT_SUBJECT="CDASOFT VPS health FAIL" "$PY" "$BACKEND_DIR/scripts/enviar_alerta_vps.py" || true
  fi
  if [[ -n "${ALERT_WEBHOOK_URL:-}" ]]; then
    json_snippet="$(printf '%s' "$snippet" | tr '\n' ' ' | sed 's/"/\\"/g')"
    curl -sS -X POST -H 'Content-Type: application/json' \
      --max-time 10 \
      -d "{\"text\":\"CDASOFT VPS health FAIL ($ts): $json_snippet\"}" \
      "$ALERT_WEBHOOK_URL" >/dev/null 2>&1 || true
  fi
  echo "$now" > "$STAMP_FILE"
fi

exit "$rc"
