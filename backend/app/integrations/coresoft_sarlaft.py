"""Identidad y listas nacionales SARLAFT vía CoreSoft."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Literal

from app.core.config import settings
from app.integrations.coresoft_http import CoreSoftError, coresoft_enabled, coresoft_get
from app.utils.sarlaft_lugar import humanize_lugar_colombia

NationalStatus = Literal["hit", "clean", "error_fuente", "omitido"]


def _digits(raw: str) -> str:
    return re.sub(r"\D", "", (raw or "").strip())


def _alnum(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", (raw or "").strip().upper())


def _map_tipo_doc(doc_type: str | None, *, for_procuraduria: bool = False) -> str:
    raw = (doc_type or "CC").strip().upper()
    if for_procuraduria:
        allowed = {"CC", "CE", "NIT", "PEP", "PPT"}
        return raw if raw in allowed else "CC"
    mapping = {"CC": "cc", "CE": "ce", "TI": "ti", "PA": "pa", "PEP": "pep", "PPT": "ppt"}
    return mapping.get(raw, "cc")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def consultar_cedula(documento: str) -> dict[str, Any]:
    doc = _digits(documento)
    if len(doc) < 5:
        raise CoreSoftError("La cédula debe tener al menos 5 dígitos.")
    path = (settings.CORESOFT_CEDULA_SERVICE_PATH or "/api/cedula").strip()
    raw = coresoft_get(
        path,
        params={"documento": doc},
        cache_key=f"cedula|{doc}",
    )
    if not bool(raw.get("success")) and not (raw.get("nombre") or "").strip():
        raise CoreSoftError("CoreSoft no devolvió datos de cédula.", body=raw)
    ciudad = str(raw.get("ciudad") or "").strip() or None
    return {
        "subject_type": "natural",
        "encontrado": True,
        "doc_type": "CC",
        "doc_number": str(raw.get("documento") or doc),
        "full_name": str(raw.get("nombre") or "").strip(),
        "primer_nombre": str(raw.get("primer_nombre") or "").strip() or None,
        "segundo_nombre": str(raw.get("segundo_nombre") or "").strip() or None,
        "primer_apellido": str(raw.get("primer_apellido") or "").strip() or None,
        "segundo_apellido": str(raw.get("segundo_apellido") or "").strip() or None,
        "sexo": str(raw.get("sexo") or "").strip() or None,
        "fecha_nacimiento": str(raw.get("fecha_nacimiento") or "").strip() or None,
        "fecha_expedicion": str(raw.get("fecha_expedicion") or "").strip() or None,
        "lugar_nacimiento": humanize_lugar_colombia(str(raw.get("lugar_nacimiento") or ""), ciudad=ciudad),
        "lugar_expedicion": humanize_lugar_colombia(str(raw.get("lugar_expedicion") or ""), ciudad=ciudad),
        "direccion": str(raw.get("direccion") or "").strip() or None,
        "ciudad": ciudad,
        "telefono": str(raw.get("telefono") or "").strip() or None,
        "celular": str(raw.get("celular") or "").strip() or None,
        "email": str(raw.get("email") or "").strip() or None,
        "cached": bool(raw.get("cached")),
        "fuente": "coresoft_cedula",
    }


def consultar_rues(nit: str) -> dict[str, Any]:
    termino = _digits(nit) or (nit or "").strip()
    if len(termino) < 3:
        raise CoreSoftError("El NIT debe tener al menos 3 caracteres.")
    path = (settings.CORESOFT_RUES_SERVICE_PATH or "/api/rues").strip()
    raw = coresoft_get(
        path,
        params={"termino": termino},
        cache_key=f"rues|{termino}",
    )
    empresas = raw.get("empresas") if isinstance(raw.get("empresas"), list) else []
    picked: dict[str, Any] | None = None
    want = _digits(termino)
    for item in empresas:
        if not isinstance(item, dict):
            continue
        nit_item = _digits(str(item.get("nit") or ""))
        if want and nit_item and (nit_item == want or nit_item.startswith(want) or want.startswith(nit_item)):
            picked = item
            break
    if picked is None and empresas and isinstance(empresas[0], dict):
        picked = empresas[0]
    if not picked:
        raise CoreSoftError("CoreSoft no encontró la empresa en RUES.", body={"total": raw.get("total")})
    return {
        "subject_type": "juridica",
        "encontrado": True,
        "doc_type": "NIT",
        "doc_number": str(picked.get("nit") or termino).strip(),
        "full_name": str(picked.get("razon_social") or "").strip(),
        "matricula": str(picked.get("matricula") or "").strip() or None,
        "camara": str(picked.get("camara") or "").strip() or None,
        "estado": str(picked.get("estado") or "").strip() or None,
        "tipo_sociedad": str(picked.get("tipo_sociedad") or "").strip() or None,
        "ciiu": str(picked.get("ciiu") or "").strip() or None,
        "descripcion_ciiu": str(picked.get("descripcion_ciiu") or "").strip() or None,
        "fecha_matricula": str(picked.get("fecha_matricula") or "").strip() or None,
        "ultimo_ano_renovado": str(picked.get("ultimo_ano_renovado") or "").strip() or None,
        "cached": bool(raw.get("cached")),
        "fuente": "coresoft_rues",
    }


def _summarize_antecedentes(*, fuente: str, raw: dict[str, Any]) -> dict[str, Any]:
    resultado = raw.get("resultado") if isinstance(raw.get("resultado"), dict) else {}
    tiene = raw.get("tiene_antecedentes")
    if tiene is None:
        tiene = resultado.get("tiene_antecedentes")
    mensaje = str(resultado.get("mensaje") or raw.get("mensaje") or "").strip() or None
    nombre = str(resultado.get("nombre") or raw.get("nombre") or "").strip() or None
    hit = bool(tiene) if tiene is not None else False
    if not hit and mensaje:
        low = mensaje.lower()
        positives = ("registra antecedentes", "tiene asuntos", "sancion", "inhabilid", "encontró")
        negatives = ("no registra", "no tiene", "sin antecedentes", "no se encontraron")
        if any(tok in low for tok in positives) and not any(tok in low for tok in negatives):
            hit = True
    status: NationalStatus = "hit" if hit else "clean"
    return {
        "fuente": fuente,
        "status": status,
        "hit": hit,
        "mensaje": mensaje,
        "nombre": nombre,
        "consulted_at": str(raw.get("timestamp") or resultado.get("fecha_consulta") or _now_iso()),
        "cached": bool(raw.get("cached")),
    }


def consultar_policia(documento: str, doc_type: str | None = None) -> dict[str, Any]:
    doc = _digits(documento) or _alnum(documento)
    path = (settings.CORESOFT_POLICIA_SERVICE_PATH or "/api/antecedentes_policia").strip()
    raw = coresoft_get(
        path,
        params={"cedula": doc, "tipoDoc": _map_tipo_doc(doc_type)},
        cache_key=f"policia|{doc}|{_map_tipo_doc(doc_type)}",
    )
    return _summarize_antecedentes(fuente="policia", raw=raw)


def consultar_procuraduria(documento: str, doc_type: str | None = None) -> dict[str, Any]:
    doc = _digits(documento) or _alnum(documento)
    tipo = _map_tipo_doc(doc_type, for_procuraduria=True)
    path = (settings.CORESOFT_PROCURADURIA_SERVICE_PATH or "/api/antecedentes_procuraduria").strip()
    raw = coresoft_get(
        path,
        params={"cedula": doc, "tipoDoc": tipo},
        cache_key=f"procuraduria|{doc}|{tipo}",
    )
    return _summarize_antecedentes(fuente="procuraduria", raw=raw)


def consultar_contraloria(documento: str, doc_type: str | None = None) -> dict[str, Any]:
    doc = _digits(documento) or _alnum(documento)
    path = (settings.CORESOFT_CONTRALORIA_SERVICE_PATH or "/api/contraloria").strip()
    raw = coresoft_get(
        path,
        params={"documento": doc, "tipoDoc": _map_tipo_doc(doc_type)},
        cache_key=f"contraloria|{doc}|{_map_tipo_doc(doc_type)}",
    )
    return _summarize_antecedentes(fuente="contraloria", raw=raw)


def _safe_call(fn, documento: str, doc_type: str | None, fuente: str) -> dict[str, Any]:
    try:
        result = fn(documento, doc_type)
        result["fuente"] = fuente
        return result
    except CoreSoftError as exc:
        return {
            "fuente": fuente,
            "status": "error_fuente",
            "hit": False,
            "mensaje": str(exc)[:300],
            "nombre": None,
            "consulted_at": _now_iso(),
            "cached": False,
        }


def consultar_listas_nacionales(
    documento: str,
    *,
    doc_type: str | None = None,
    subject_type: str = "natural",
) -> dict[str, Any]:
    """Policía + Procuraduría + Contraloría en paralelo. Nunca inventa 'sin antecedentes' si la fuente falló."""
    if not coresoft_enabled():
        raise CoreSoftError("CoreSoft no está habilitado para listas nacionales.")
    is_juridica = (subject_type or "").strip().lower() == "juridica"
    jobs: dict[str, tuple] = {
        "procuraduria": (consultar_procuraduria, documento, "NIT" if is_juridica else doc_type),
        "contraloria": (consultar_contraloria, documento, "NIT" if is_juridica else doc_type),
    }
    if not is_juridica:
        jobs["policia"] = (consultar_policia, documento, doc_type)
    out: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            pool.submit(_safe_call, fn, doc, tipo, key): key
            for key, (fn, doc, tipo) in jobs.items()
        }
        for fut in as_completed(futures):
            key = futures[fut]
            out[key] = fut.result()
    if is_juridica:
        out["policia"] = {
            "fuente": "policia",
            "status": "omitido",
            "hit": False,
            "mensaje": "No aplica a persona jurídica.",
            "nombre": None,
            "consulted_at": _now_iso(),
            "cached": False,
        }
    any_hit = any(bool(v.get("hit")) for v in out.values())
    colombia_ok = all(
        out.get(k, {}).get("status") in {"hit", "clean", "omitido"}
        for k in ("policia", "procuraduria", "contraloria")
    )
    return {
        "sources": out,
        "any_hit": any_hit,
        "colombia_coverage": bool(colombia_ok),
        "responded": [k for k, v in out.items() if v.get("status") in {"hit", "clean", "omitido"}],
    }
