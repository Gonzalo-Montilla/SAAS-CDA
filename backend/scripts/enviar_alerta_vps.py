"""Envía por correo una alerta del VPS. Usa el mismo Resend/SMTP del backend."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / ".env")

from app.utils.email import enviar_email  # noqa: E402


def main() -> int:
    destinatario = (os.environ.get("ALERT_EMAIL") or "").strip()
    if not destinatario:
        print("ALERT_EMAIL vacío: no se envía correo")
        return 0
    asunto = (os.environ.get("ALERT_SUBJECT") or "CDASOFT VPS: alerta").strip()
    cuerpo = sys.stdin.read().strip() or "Sin detalle."
    html = (
        "<p>Alerta del servidor CDASoft.</p>"
        "<pre style='white-space:pre-wrap;font-family:monospace'>"
        + cuerpo.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        + "</pre>"
    )
    ok = enviar_email(destinatario, asunto, html)
    print("alerta_enviada" if ok else "alerta_no_enviada")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
