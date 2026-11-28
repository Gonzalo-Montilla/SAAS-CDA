"""
Asientos de recaudo electrónico a partir de movimientos de caja.

No toca `movimientos_tesoreria` (caja fuerte).
"""
from __future__ import annotations

from datetime import date, datetime, time as dt_time, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Any, Iterable, Sequence
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.timezone_utils import as_naive_utc, utc_naive_now
from app.models.caja import MovimientoCaja
from app.models.recaudo import (
    ALIAS_CANAL_CUENTA_PRINCIPAL,
    BILLETERAS_BARRIDO,
    CANALES_TRANSFERENCIA,
    ORIGENES_COBRO,
    MovimientoRecaudo,
)

METODOS_SIN_RECAUDO = frozenset(
    {
        "efectivo",
        "credismart",
        "sistecredito",
        "reinspeccion_exenta",
        "auditoria_exenta",
        "mixto",
    }
)

MENSAJE_CANAL_OBLIGATORIO = (
    "Indica si la transferencia fue a Nequi, Daviplata o la cuenta principal del CDA."
)
NOMBRE_CUENTA_PRINCIPAL_DEFAULT = "Cuenta principal"


def nombre_cuenta_principal(tenant) -> str:
    if tenant is None:
        return NOMBRE_CUENTA_PRINCIPAL_DEFAULT
    raw = str(getattr(tenant, "cuenta_principal_nombre", None) or "").strip()
    return raw or NOMBRE_CUENTA_PRINCIPAL_DEFAULT


def normalizar_canal_transferencia(canal: str | None) -> str | None:
    c = (canal or "").strip().lower()
    if c in ALIAS_CANAL_CUENTA_PRINCIPAL:
        return "cuenta_principal"
    if c in CANALES_TRANSFERENCIA:
        return c
    return None


COLOMBIA_TZ = ZoneInfo("America/Bogota")


def hoy_colombia() -> date:
    return datetime.now(COLOMBIA_TZ).date()


def bounds_dia_colombia_utc_naive(target_date: date) -> tuple[datetime, datetime]:
    start_local = datetime.combine(target_date, dt_time.min, tzinfo=COLOMBIA_TZ)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    return start_utc, end_utc


def resolver_rango_recaudo(
    fecha: date | None,
    fecha_desde: date | None,
    fecha_hasta: date | None,
) -> tuple[date, date]:
    """Rango inclusive en calendario Colombia. Si no llega nada, el día de hoy."""
    hoy = hoy_colombia()
    if fecha_desde or fecha_hasta:
        d0 = fecha_desde or fecha or hoy
        d1 = fecha_hasta or fecha or hoy
    elif fecha:
        d0 = d1 = fecha
    else:
        d0 = d1 = hoy
    if d1 < d0:
        d0, d1 = d1, d0
    if (d1 - d0).days > 90:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El rango de recaudo no puede ser mayor a 90 días.",
        )
    return d0, d1


def bounds_rango_colombia_utc_naive(fecha_desde: date, fecha_hasta: date) -> tuple[datetime, datetime]:
    inicio, _ = bounds_dia_colombia_utc_naive(fecha_desde)
    _, fin = bounds_dia_colombia_utc_naive(fecha_hasta)
    return inicio, fin


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")


def necesita_canal_transferencia(
    metodo: str | None,
    desglose_mixto: dict | None = None,
) -> bool:
    metodo_n = (metodo or "").strip().lower()
    if metodo_n == "transferencia":
        return True
    if metodo_n == "mixto":
        return _decimal((desglose_mixto or {}).get("transferencia")) > 0
    return False


def exigir_canal_transferencia(
    metodo: str | None,
    canal: str | None,
    desglose_mixto: dict | None = None,
) -> str | None:
    """Devuelve el canal normalizado o None. 400 si hace falta y no viene."""
    if not necesita_canal_transferencia(metodo, desglose_mixto):
        return None
    c = normalizar_canal_transferencia(canal)
    if c not in CANALES_TRANSFERENCIA:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=MENSAJE_CANAL_OBLIGATORIO,
        )
    return c


def canal_para_metodo(metodo: str | None, canal: str | None) -> str | None:
    if (metodo or "").strip().lower() != "transferencia":
        return None
    return normalizar_canal_transferencia(canal)


def resolver_destino_origen(
    metodo: str | None,
    canal: str | None = None,
) -> tuple[str, str] | None:
    """
    Mapea método de Caja (+ canal de transferencia) a (destino, origen).
    None = no asentar recaudo (efectivo, cartera, exento, inválido).
    """
    metodo_n = (metodo or "").strip().lower()
    if not metodo_n or metodo_n in METODOS_SIN_RECAUDO:
        return None
    if metodo_n == "tarjeta_debito":
        return ("cuenta_principal", "datafono_debito")
    if metodo_n == "tarjeta_credito":
        return ("cuenta_principal", "datafono_credito")
    if metodo_n == "transferencia":
        c = (canal or "").strip().lower()
        if c == "nequi":
            return ("nequi", "transferencia")
        if c == "daviplata":
            return ("daviplata", "transferencia")
        if c in ALIAS_CANAL_CUENTA_PRINCIPAL:
            return ("cuenta_principal", "transferencia")
        return None
    return None


def plan_asientos_recaudo(
    lineas: Iterable[tuple[str, Decimal | float | int | str, str | None]],
) -> list[dict[str, Any]]:
    """
    lineas: (metodo, monto, canal). Omite $0, cartera y efectivo.
    """
    asientos: list[dict[str, Any]] = []
    for metodo, monto, canal in lineas:
        mapped = resolver_destino_origen(metodo, canal)
        if not mapped:
            continue
        valor = _decimal(monto)
        if valor <= 0:
            continue
        destino, origen = mapped
        asientos.append(
            {
                "destino": destino,
                "origen": origen,
                "monto": valor,
            }
        )
    return asientos


def anular_recaudo_de_movimientos(
    db: Session,
    movimiento_ids: Sequence[UUID],
    *,
    anulado_por: UUID,
    motivo: str = "Cambio de método de pago",
) -> int:
    ids = [mid for mid in movimiento_ids if mid]
    if not ids:
        return 0
    ahora = utc_naive_now()
    rows = (
        db.query(MovimientoRecaudo)
        .filter(
            MovimientoRecaudo.movimiento_caja_id.in_(ids),
            MovimientoRecaudo.anulado.is_(False),
        )
        .all()
    )
    for rec in rows:
        rec.anulado = True
        rec.motivo_anulacion = motivo
        rec.anulado_por = anulado_por
        rec.fecha_anulacion = ahora
    return len(rows)


def asentar_recaudo_de_movimientos(
    db: Session,
    movimientos: Sequence[MovimientoCaja],
    *,
    sucursal_id: UUID | None,
    created_by: UUID,
    canal_transferencia: str | None,
) -> list[MovimientoRecaudo]:
    creados: list[MovimientoRecaudo] = []
    ahora = utc_naive_now()
    for mov in movimientos:
        if getattr(mov, "anulado", False):
            continue
        monto = _decimal(mov.monto)
        if monto <= 0:
            continue
        metodo = str(getattr(mov, "metodo_pago", None) or "")
        canal = canal_para_metodo(metodo, getattr(mov, "canal_transferencia", None) or canal_transferencia)
        mapped = resolver_destino_origen(metodo, canal)
        if not mapped:
            continue
        if mov.id is None:
            db.flush()
        destino, origen = mapped
        rec = MovimientoRecaudo(
            tenant_id=mov.tenant_id,
            sucursal_id=sucursal_id,
            destino=destino,
            origen=origen,
            tipo="ingreso",
            monto=monto,
            concepto=mov.concepto or "Recaudo electrónico",
            movimiento_caja_id=mov.id,
            vehiculo_id=mov.vehiculo_id,
            caja_id=mov.caja_id,
            fecha_movimiento=as_naive_utc(getattr(mov, "created_at", None)) or ahora,
            created_by=created_by,
        )
        db.add(rec)
        creados.append(rec)
    return creados


def monto_con_signo(tipo: str | None, monto: Any) -> Decimal:
    valor = abs(_decimal(monto))
    if (tipo or "ingreso").strip().lower() == "egreso":
        return -valor
    return valor


def es_origen_cobro(origen: str | None) -> bool:
    return (origen or "").strip().lower() in ORIGENES_COBRO


def plan_barrido(
    origen_destino: str | None,
    monto: Any,
    saldo_origen: Any,
) -> list[dict[str, Any]]:
    origen = (origen_destino or "").strip().lower()
    if origen not in BILLETERAS_BARRIDO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se barre Nequi o Daviplata hacia la cuenta principal.",
        )
    valor = _decimal(monto)
    if valor <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El monto a barrer debe ser mayor a 0.",
        )
    saldo = _decimal(saldo_origen)
    if valor > saldo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No hay saldo suficiente en {origen}. Saldo disponible: ${saldo:,.0f}.",
        )
    return [
        {"tipo": "egreso", "destino": origen, "origen": "barrido", "monto": valor},
        {
            "tipo": "ingreso",
            "destino": "cuenta_principal",
            "origen": "barrido",
            "monto": valor,
        },
    ]


def plan_conciliacion_datafono(bruto: Any, neto_extracto: Any) -> dict[str, Any]:
    bruto_v = _decimal(bruto)
    neto_v = _decimal(neto_extracto)
    if bruto_v <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No hay recaudo de datáfono ese día para conciliar.",
        )
    if neto_v < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El neto del extracto no puede ser negativo.",
        )
    if neto_v > bruto_v:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El neto del extracto no puede ser mayor que el bruto cobrado en Caja.",
        )
    comision = bruto_v - neto_v
    if comision <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El extracto cuadra con el bruto. No hay comisión que registrar.",
        )
    return {
        "tipo": "egreso",
        "destino": "cuenta_principal",
        "origen": "comision_datafono",
        "monto": comision,
    }


def destino_recaudo_desde_metodo(metodo: str | None) -> str | None:
    """Fuente de Registrar movimiento → destino de recaudo. None = no toca recaudo (efectivo, cheque)."""
    m = (metodo or "").strip().lower()
    if m in ("nequi", "daviplata"):
        return m
    if m in ALIAS_CANAL_CUENTA_PRINCIPAL or m in ("transferencia", "consignacion"):
        return "cuenta_principal"
    return None


def plan_movimiento_fuente_recaudo(
    metodo: str | None,
    tipo: str | None,
    monto: Any,
    saldo_destino: Any,
) -> dict[str, Any]:
    destino = destino_recaudo_desde_metodo(metodo)
    if not destino:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esa fuente no mueve recaudo electrónico.",
        )
    tipo_n = (tipo or "").strip().lower()
    if tipo_n not in ("ingreso", "egreso"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El movimiento debe ser ingreso o egreso.",
        )
    valor = _decimal(monto)
    if valor <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El monto debe ser mayor a 0.",
        )
    if tipo_n == "egreso":
        saldo = _decimal(saldo_destino)
        if valor > saldo:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No hay saldo suficiente en {destino}. Saldo disponible: ${saldo:,.0f}.",
            )
    return {
        "tipo": tipo_n,
        "destino": destino,
        "origen": "tesoreria",
        "monto": valor,
    }


def saldos_por_destino(rows: Iterable[Any]) -> dict[str, Decimal]:
    saldos = {
        "cuenta_principal": Decimal(0),
        "nequi": Decimal(0),
        "daviplata": Decimal(0),
    }
    for rec in rows:
        destino = str(getattr(rec, "destino", None) or "")
        if destino not in saldos:
            continue
        saldos[destino] += monto_con_signo(
            getattr(rec, "tipo", None),
            getattr(rec, "monto", 0),
        )
    return saldos

