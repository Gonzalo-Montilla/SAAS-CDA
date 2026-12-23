"""Pasa fotos de recepción de observaciones (base64) a archivos en disco.

Orden seguro:
  1) dry-run (default): cuenta cuántos trámites faltan.
  2) --execute --limit N: copia, relee y solo entonces quita el base64.
  3) Si una foto no se puede releer, ese trámite no se toca.

Uso en el VPS, desde backend:
  ./venv/bin/python -m scripts.migrar_fotos_recepcion
  ./venv/bin/python -m scripts.migrar_fotos_recepcion --execute --limit 200
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import SessionLocal  # noqa: E402
from app.services.recepcion_fotos import (  # noqa: E402
    RecepcionFotoError,
    observaciones_tiene_base64,
    persistir_fotos_observaciones,
    verificar_fotos_en_disco,
)


def _count_pendientes(db, tenant_id: str | None) -> int:
    sql = """
        SELECT COUNT(*)
        FROM vehiculos_proceso
        WHERE observaciones LIKE '%data:image%'
    """
    params = {}
    if tenant_id:
        sql += " AND tenant_id = :tenant_id"
        params["tenant_id"] = tenant_id
    return int(db.execute(text(sql), params).scalar() or 0)


def _fetch_lote(db, limit: int, tenant_id: str | None):
    sql = """
        SELECT id::text AS id, tenant_id::text AS tenant_id, placa, observaciones
        FROM vehiculos_proceso
        WHERE observaciones LIKE '%data:image%'
    """
    params: dict = {"limit": limit}
    if tenant_id:
        sql += " AND tenant_id = :tenant_id"
        params["tenant_id"] = tenant_id
    sql += " ORDER BY fecha_registro ASC LIMIT :limit"
    return db.execute(text(sql), params).mappings().all()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migra fotos de recepción a disco.")
    parser.add_argument("--execute", action="store_true", help="Sin este flag solo cuenta.")
    parser.add_argument("--limit", type=int, default=200, help="Trámites por lote.")
    parser.add_argument("--tenant-id", default="", help="Opcional: un solo tenant.")
    args = parser.parse_args()
    tenant_id = args.tenant_id.strip() or None
    limit = max(1, min(args.limit, 1000))

    db = SessionLocal()
    try:
        pendientes = _count_pendientes(db, tenant_id)
        print(f"Pendientes con fotos en base64: {pendientes}")
        if not args.execute:
            print("Dry-run. Para migrar: --execute --limit 200")
            return

        lote = _fetch_lote(db, limit, tenant_id)
        ok = 0
        fail = 0
        for row in lote:
            raw = row["observaciones"]
            if not observaciones_tiene_base64(raw):
                continue
            try:
                stored = persistir_fotos_observaciones(
                    raw,
                    tenant_id=row["tenant_id"],
                    vehiculo_id=row["id"],
                )
                verificar_fotos_en_disco(
                    stored,
                    tenant_id=row["tenant_id"],
                    vehiculo_id=row["id"],
                )
                db.execute(
                    text(
                        """
                        UPDATE vehiculos_proceso
                        SET observaciones = :observaciones
                        WHERE id = :id
                        """
                    ),
                    {"observaciones": stored, "id": row["id"]},
                )
                db.commit()
                ok += 1
            except (RecepcionFotoError, OSError, json.JSONDecodeError) as exc:
                db.rollback()
                fail += 1
                print(f"FALLO placa={row['placa']} id={row['id']}: {exc}")
        restantes = _count_pendientes(db, tenant_id)
        print(f"Lote: ok={ok} fallos={fail} restantes={restantes}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
