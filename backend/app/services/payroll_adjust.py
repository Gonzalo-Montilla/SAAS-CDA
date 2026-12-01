"""Copia del documento DIAN autorizado y armado del predecesor de la nota 103.

Si la nota falla, el desprendible vuelve a esa copia. El código bueno no se borra.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal

_DECIMALS = {"extra_diurna", "extra_nocturna", "extra_domingo", "solidaridad_pct"}
_DATES = {"vacaciones_start", "vacaciones_end", "issued_on"}
_BOOLS = {"days_touched"}
_INTS = {
    "days_worked",
    "incapacity_days",
    "loan",
    "libranza",
    "sueldo",
    "auxilio",
    "extra_diurna_pago",
    "extra_nocturna_pago",
    "extra_domingo_pago",
    "incapacidad",
    "salud",
    "pension",
    "solidaridad",
    "devengado",
    "deducido",
    "neto",
    "primera_quincena",
    "segunda_quincena",
    "ibc",
    "pila_total",
    "prima_amount",
    "intereses_amount",
    "cesantias_amount",
    "vacaciones_days",
    "vacaciones_amount",
    "issued_ambiente",
}
_TEXT = {"cune", "sequence_code", "emision_id", "issued_time", "issued_xml"}


def _iso(value) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


def capture_authorized(slip) -> None:
    """Guarda el documento que la DIAN ya autorizó, antes de pisarlo con una corrección."""
    if not getattr(slip, "cune", None):
        return
    data: dict = {}
    for key in _DECIMALS | _DATES | _BOOLS | _INTS | _TEXT:
        value = getattr(slip, key, None)
        if key in _DATES:
            data[key] = _iso(value)
        elif key in _DECIMALS:
            data[key] = str(value if value is not None else 0)
        elif key in _BOOLS:
            data[key] = bool(value)
        elif key == "vacaciones_days":
            data[key] = int(value) if value is not None else None
        elif key in _INTS:
            data[key] = int(value or 0)
        else:
            data[key] = value
    if not data.get("issued_xml"):
        data["issued_xml"] = "102"
        slip.issued_xml = "102"
    slip.accepted_accrued = int(slip.devengado or 0)
    slip.accepted_deducted = int(slip.deducido or 0)
    slip.accepted_net = int(slip.neto or 0)
    slip.dian_snapshot = json.dumps(data, ensure_ascii=True)


def snapshot_dict(slip) -> dict | None:
    raw = getattr(slip, "dian_snapshot", None)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def restore_authorized(slip) -> bool:
    data = snapshot_dict(slip)
    if not data or not data.get("cune"):
        if not getattr(slip, "prior_cune", None):
            return False
        slip.cune = slip.prior_cune
        if getattr(slip, "prior_sequence", None):
            slip.sequence_code = slip.prior_sequence
        if getattr(slip, "prior_emision", None):
            slip.emision_id = slip.prior_emision
        if getattr(slip, "prior_issued_on", None):
            slip.issued_on = slip.prior_issued_on
        if getattr(slip, "prior_issued_time", None):
            slip.issued_time = slip.prior_issued_time
        if getattr(slip, "prior_ambiente", None):
            slip.issued_ambiente = slip.prior_ambiente
        slip.issued_xml = "102"
        slip.status = "aceptada"
        slip.pending_adjust = False
        slip.adjust_kind = None
        return True
    for key, value in data.items():
        if key in _DATES:
            setattr(slip, key, date.fromisoformat(value) if value else None)
        elif key in _DECIMALS:
            setattr(slip, key, Decimal(str(value if value is not None else 0)))
        elif key in _INTS and key == "vacaciones_days":
            setattr(slip, key, int(value) if value is not None else None)
        elif key in _INTS:
            setattr(slip, key, int(value or 0))
        elif key in _BOOLS:
            setattr(slip, key, bool(value))
        elif key in _TEXT:
            setattr(slip, key, value)
    slip.status = "aceptada"
    slip.pending_adjust = False
    slip.adjust_kind = None
    return True


def split_sequence(sequence_code: str | None, prefix: str) -> tuple[str, str]:
    code = (sequence_code or "").strip()
    pref = (prefix or "NDX").strip() or "NDX"
    if code.startswith(pref) and code[len(pref):].isdigit():
        return pref, code[len(pref):]
    match = re.search(r"(\d+)$", code)
    if match and code[: match.start()]:
        return code[: match.start()], match.group(1)
    return pref, code or "0"


def _hora(value: str | None) -> str:
    text = (value or "").strip()
    match = re.match(r"^(\d{2}:\d{2}:\d{2})", text)
    return match.group(1) if match else "00:00:00"


def predecessor_block(
    slip,
    emp,
    *,
    employer_nit: str,
    software_pin: str,
    prefix: str,
) -> dict:
    data = snapshot_dict(slip) or {}
    pref, consecutivo = split_sequence(data.get("sequence_code") or slip.sequence_code, prefix)
    fecha = data.get("issued_on") or _iso(getattr(slip, "issued_on", None)) or ""
    hora = _hora(data.get("issued_time") or getattr(slip, "issued_time", None))
    ambiente = data.get("issued_ambiente")
    if ambiente is None:
        ambiente = getattr(slip, "issued_ambiente", None) or 2
    tipo_xml = str(data.get("issued_xml") or getattr(slip, "issued_xml", None) or "102")
    dev = data.get("devengado")
    ded = data.get("deducido")
    neto = data.get("neto")
    if dev is None:
        dev, ded, neto = slip.devengado, slip.deducido, slip.neto
    cune = data.get("cune") or slip.cune
    return {
        "prefijo": pref,
        "consecutivo": consecutivo,
        "fecha_gen": fecha,
        "hora_gen": hora,
        "cune": cune,
        "devengados_total": str(int(dev or 0)),
        "deducciones_total": str(int(ded or 0)),
        "comprobante_total": str(int(neto or 0)),
        "nit": employer_nit,
        "numero_documento": (getattr(emp, "document_number", None) or "").strip(),
        "tipo_xml": tipo_xml,
        "software_pin": software_pin,
        "ambiente": str(int(ambiente)),
    }
