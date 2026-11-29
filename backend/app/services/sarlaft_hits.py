"""Normaliza hits_json SARLAFT (OpenSanctions legado + listas nacionales)."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse


def opensanctions_results_from_hits(hits_json: Any) -> list[dict]:
    if isinstance(hits_json, list):
        return [row for row in hits_json if isinstance(row, dict)]
    if isinstance(hits_json, dict):
        raw = hits_json.get("opensanctions")
        if isinstance(raw, list):
            return [row for row in raw if isinstance(row, dict)]
    return []


def national_sources_from_hits(hits_json: Any) -> dict[str, dict]:
    if not isinstance(hits_json, dict):
        return {}
    raw = hits_json.get("national")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict] = {}
    for key, value in raw.items():
        if isinstance(value, dict):
            out[str(key)] = value
    return out


def identity_from_hits(hits_json: Any) -> dict[str, Any] | None:
    if not isinstance(hits_json, dict):
        return None
    raw = hits_json.get("identity")
    return raw if isinstance(raw, dict) else None


def score_as_percent(score: Any) -> float | None:
    """OpenSanctions suele venir 0–1; el caso guarda 0–100. El oficial ve porcentaje."""
    try:
        val = float(score)
    except (TypeError, ValueError):
        return None
    if val <= 1.0001:
        return round(val * 100.0, 2)
    return round(val, 2)


def score_as_unit(score: Any) -> float:
    """Normaliza score OS a 0–1."""
    pct = score_as_percent(score)
    if pct is None:
        return 0.0
    return round(pct / 100.0, 4)


def normalize_identifier(raw: str | None) -> str:
    compact = (raw or "").upper()
    for ch in (" ", ".", "-", "_", "/", "\\"):
        compact = compact.replace(ch, "")
    return compact


_HIT_ID_PROP_KEYS = (
    "idNumber",
    "passportNumber",
    "taxNumber",
    "registrationNumber",
    "nationalId",
    "fiscalId",
    "vatCode",
    "innCode",
    "ogrnCode",
)


def hit_identifier_values(hit: dict[str, Any] | None) -> set[str]:
    if not isinstance(hit, dict):
        return set()
    props = hit.get("properties") if isinstance(hit.get("properties"), dict) else {}
    out: set[str] = set()
    for key in _HIT_ID_PROP_KEYS:
        raw = props.get(key) if isinstance(props, dict) else None
        values = raw if isinstance(raw, list) else ([raw] if raw is not None else [])
        for item in values:
            norm = normalize_identifier(str(item) if item is not None else "")
            if norm:
                out.add(norm)
    return out


def identifiers_overlap(hit: dict[str, Any] | None, consulted_doc: str | None) -> bool:
    """True si la lista trae el mismo documento que consultamos."""
    wanted = normalize_identifier(usable_doc_number(consulted_doc))
    if not wanted:
        return False
    ids = hit_identifier_values(hit)
    if wanted in ids:
        return True
    if len(wanted) < 5:
        return False
    for item in ids:
        if len(item) >= 5 and (wanted in item or item in wanted):
            return True
    return False


def opensanctions_precision_decision(
    hits: list[dict] | None,
    consulted_doc: str | None,
    *,
    name_threshold: float = 0.75,
    auto_red_threshold: float = 0.95,
) -> dict[str, Any]:
    """Alerta OS solo con documento coincidente o nombre casi exacto (homónimo no abre DDI)."""
    rows = [row for row in (hits or []) if isinstance(row, dict)]
    max_score = 0.0
    id_match = False
    for hit in rows:
        score = score_as_unit(hit.get("score"))
        if score > max_score:
            max_score = score
        if identifiers_overlap(hit, consulted_doc):
            id_match = True
    auto_red = max(float(auto_red_threshold or 0.95), float(name_threshold or 0.75))
    if id_match:
        risk_level = "rojo" if max_score >= auto_red else "amarillo"
        return {
            "should_alert": True,
            "reason": "documento_coincide",
            "risk_level": risk_level,
            "max_score": max_score,
            "id_match": True,
        }
    if max_score >= auto_red:
        return {
            "should_alert": True,
            "reason": "nombre_casi_exacto",
            "risk_level": "rojo",
            "max_score": max_score,
            "id_match": False,
        }
    reason = "homonimo_sin_documento" if max_score >= float(name_threshold or 0.75) else "sin_coincidencia_relevante"
    return {
        "should_alert": False,
        "reason": reason,
        "risk_level": "verde",
        "max_score": max_score,
        "id_match": False,
    }


def _first_prop(props: dict[str, Any] | None, *keys: str) -> str | None:
    if not isinstance(props, dict):
        return None
    for key in keys:
        raw = props.get(key)
        if isinstance(raw, list):
            for item in raw:
                val = str(item or "").strip()
                if val:
                    return val
        elif raw is not None:
            val = str(raw).strip()
            if val:
                return val
    return None


def _join_prop(props: dict[str, Any] | None, *keys: str, limit: int = 3) -> str | None:
    if not isinstance(props, dict):
        return None
    found: list[str] = []
    seen: set[str] = set()
    for key in keys:
        raw = props.get(key)
        values = raw if isinstance(raw, list) else ([raw] if raw is not None else [])
        for item in values:
            val = str(item or "").strip()
            if not val or val.lower() in seen:
                continue
            seen.add(val.lower())
            found.append(val)
            if len(found) >= limit:
                return " · ".join(found)
    return " · ".join(found) if found else None


def list_match_summaries(
    hits_json: Any,
    *,
    pagador: bool = False,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Nombres que trajo la lista, para que el oficial compare vs el consultado."""
    os_hits = opensanctions_results_from_hits(hits_json)
    if pagador and isinstance(hits_json, dict):
        raw_pag = hits_json.get("opensanctions_pagador")
        if isinstance(raw_pag, list) and raw_pag:
            os_hits = [row for row in raw_pag if isinstance(row, dict)]
    rows: list[dict[str, Any]] = []
    for hit in os_hits:
        caption = str(hit.get("caption") or "").strip()
        if not caption:
            continue
        props = hit.get("properties") if isinstance(hit.get("properties"), dict) else {}
        datasets = hit.get("datasets")
        dataset_label = None
        if isinstance(datasets, list):
            labels = [str(x).strip() for x in datasets if str(x).strip()]
            if labels:
                dataset_label = ", ".join(labels[:3])
        rows.append(
            {
                "caption": caption[:220],
                "score_percent": score_as_percent(hit.get("score")),
                "schema": str(hit.get("schema") or "").strip() or None,
                "datasets": dataset_label,
                "birth_date": _first_prop(props, "birthDate", "birth_date", "incorporationDate"),
                "identifiers": _join_prop(props, "idNumber", "passportNumber", "taxNumber", "registrationNumber"),
                "source": "Listas internacionales",
            }
        )
    rows.sort(key=lambda item: float(item.get("score_percent") or 0), reverse=True)

    national = national_sources_from_hits(hits_json)
    if pagador and isinstance(hits_json, dict):
        raw_nat = hits_json.get("national_pagador")
        if isinstance(raw_nat, dict):
            national = {str(k): v for k, v in raw_nat.items() if isinstance(v, dict)}
    for key, label in NATIONAL_LIST_META:
        item = national.get(key)
        if not isinstance(item, dict) or not bool(item.get("hit")):
            continue
        caption = str(item.get("nombre") or item.get("mensaje") or label).strip() or label
        rows.append(
            {
                "caption": caption[:220],
                "score_percent": None,
                "schema": None,
                "datasets": label,
                "birth_date": None,
                "identifiers": None,
                "source": label,
            }
        )
    return rows[:limit]


def extract_source_urls(hits_json: Any) -> list[str]:
    urls: list[str] = []
    for hit in opensanctions_results_from_hits(hits_json):
        props = hit.get("properties")
        if not isinstance(props, dict):
            continue
        source_list = props.get("sourceUrl") or props.get("website")
        if isinstance(source_list, list):
            for item in source_list:
                v = str(item or "").strip()
                if v:
                    urls.append(v)
    return urls


def colombia_coverage_from_national(sources: dict[str, dict]) -> bool:
    if not sources:
        return False
    required = ("policia", "procuraduria", "contraloria")
    return all(str(sources.get(k, {}).get("status") or "") in {"hit", "clean", "omitido"} for k in required)


def national_hit_count(sources: dict[str, dict]) -> int:
    return sum(1 for row in sources.values() if bool(row.get("hit")))


_RISK_RANK = {"verde": 0, "amarillo": 1, "rojo": 2}


def subject_type_from_doc(doc_type: str | None) -> str:
    """NIT = persona jurídica; el resto (CC/CE/PA/…) es natural."""
    return "juridica" if (doc_type or "").strip().upper() == "NIT" else "natural"


def usable_doc_number(doc: str | None) -> str:
    """Vacío o placeholders (N/D) no se consultan en listas."""
    raw = (doc or "").strip()
    if not raw:
        return ""
    compact = raw.upper().replace(" ", "").replace(".", "")
    if compact in {"N/D", "ND", "NA", "N/A", "-", "NONE", "NULL", "S/N", "SN"}:
        return ""
    return raw


def resolve_batch_subject_type(subject_type: str | None, doc_type: str | None) -> str:
    """NIT manda sobre lo que ponga el CSV en tipo de sujeto."""
    if subject_type_from_doc(doc_type) == "juridica":
        return "juridica"
    st = (subject_type or "natural").strip().lower()
    return st if st in {"natural", "juridica"} else "natural"


def cash_amount_for_sarlaft(payment_method: str | None, total_cop: Any, mixto: dict | None = None) -> float:
    """Solo el efectivo entra al motor SARLAFT. Mixto: porción efectivo. Tarjeta/transferencia: 0."""
    method = (payment_method or "").strip().lower()
    if method == "efectivo":
        try:
            return float(total_cop or 0)
        except (TypeError, ValueError):
            return 0.0
    if method == "mixto":
        raw = mixto if isinstance(mixto, dict) else {}
        try:
            return float(raw.get("efectivo") or 0)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def upgrade_risk_level(current: str | None, incoming: str | None) -> str:
    """Nunca baja el semáforo: verde < amarillo < rojo."""
    cur = (current or "verde").strip().lower()
    inc = (incoming or "verde").strip().lower()
    if cur not in _RISK_RANK:
        cur = "verde"
    if inc not in _RISK_RANK:
        inc = "verde"
    return inc if _RISK_RANK[inc] > _RISK_RANK[cur] else cur


def risk_from_engine_alerts(alerts: list[dict] | None) -> str:
    rows = alerts if isinstance(alerts, list) else []
    if not rows:
        return "verde"
    if any(str(item.get("alert_level") or "").strip().lower() == "critica" for item in rows):
        return "rojo"
    return "amarillo"


NATIONAL_LIST_META: tuple[tuple[str, str], ...] = (
    ("policia", "Policía Nacional"),
    ("procuraduria", "Procuraduría"),
    ("contraloria", "Contraloría"),
)

OS_LIST_META: tuple[tuple[str, str], ...] = (
    ("ofac", "OFAC"),
    ("onu", "ONU"),
    ("europea", "Listas europeas"),
)


def risk_from_national_sources(sources: dict[str, dict] | None) -> str:
    """Solo coincidencias suben el semáforo. Fuente caída no es hallazgo."""
    rows = sources if isinstance(sources, dict) else {}
    if any(isinstance(item, dict) and bool(item.get("hit")) for item in rows.values()):
        return "rojo"
    return "verde"


def national_unavailable_labels(sources: dict[str, dict] | None) -> list[str]:
    rows = sources if isinstance(sources, dict) else {}
    out: list[str] = []
    for key, label in NATIONAL_LIST_META:
        item = rows.get(key)
        if isinstance(item, dict) and str(item.get("status") or "").strip().lower() == "error_fuente":
            out.append(label)
    return out


def consulted_list_rows(hits_json: Any) -> list[dict[str, Any]]:
    """Listas consultadas (no el proveedor). Omitido no entra."""
    _, coverage = source_coverage_from_hits(hits_json)
    national = national_sources_from_hits(hits_json)
    rows: list[dict[str, Any]] = []
    for key, label in OS_LIST_META:
        hit = bool(coverage.get(key))
        rows.append(
            {
                "key": key,
                "label": label,
                "status": "hit" if hit else "clean",
                "mensaje": None,
            }
        )
    for key, label in NATIONAL_LIST_META:
        item = national.get(key) if isinstance(national.get(key), dict) else None
        if not item:
            if national:
                rows.append({"key": key, "label": label, "status": "no_consultado", "mensaje": None})
            continue
        status = str(item.get("status") or "").strip().lower()
        if status == "omitido":
            continue
        rows.append(
            {
                "key": key,
                "label": label,
                "status": status or "no_consultado",
                "mensaje": str(item.get("mensaje") or "").strip() or None,
            }
        )
    return rows


def manual_consult_concept(
    risk_level: str | None,
    coverage: dict[str, bool] | None,
    *,
    unavailable: list[str] | None = None,
) -> tuple[str, str, bool]:
    """Concepto operativo de una consulta manual (no es dictamen jurídico)."""
    cov = coverage if isinstance(coverage, dict) else {}
    missing = [x for x in (unavailable or []) if str(x).strip()]
    vinc = bool(cov.get("onu") or cov.get("ofac"))
    risk = (risk_level or "verde").strip().lower()
    if risk == "rojo" and vinc:
        return (
            "RECHAZADO / ESCALAR",
            "Coincidencia en lista vinculante (ONU/OFAC). Documentar DDI y valorar ROS inmediato a SIREL.",
            True,
        )
    if risk == "rojo":
        return (
            "RECHAZADO / DDI",
            "Coincidencia en listas nacionales. El oficial decide si hay operación sospechosa. No es ROS automático.",
            False,
        )
    if risk == "amarillo":
        extra = f" {', '.join(missing)} no respondió; reconsultar esa fuente, no es un hallazgo." if missing else ""
        return (
            "REQUIERE DDI",
            f"Coincidencia parcial. El oficial decide si abre DDI.{extra}",
            False,
        )
    if missing:
        names = ", ".join(missing)
        return (
            "FAVORABLE",
            f"Sin coincidencias en las listas que respondieron. {names} no respondió: no es un hallazgo "
            "sobre este sujeto. Reconsultar en 15–30 min.",
            False,
        )
    return (
        "FAVORABLE",
        "Sin coincidencias relevantes. Puede emitir certificado de consulta.",
        False,
    )


def classify_combined_risk(
    *,
    os_risk_level: str | None = None,
    engine_alerts: list[dict] | None = None,
    national_sources: dict[str, dict] | None = None,
) -> str:
    level = upgrade_risk_level("verde", os_risk_level)
    level = upgrade_risk_level(level, risk_from_engine_alerts(engine_alerts))
    return upgrade_risk_level(level, risk_from_national_sources(national_sources))


def build_stored_hits(
    *,
    opensanctions: list[dict] | None,
    national: dict[str, dict] | None = None,
    identity: dict[str, Any] | None = None,
    precision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    os_rows = opensanctions if isinstance(opensanctions, list) else []
    ident = identity if isinstance(identity, dict) else None
    prec = precision if isinstance(precision, dict) else None
    if prec is None:
        doc = str((ident or {}).get("doc_number") or "").strip() or None
        prec = opensanctions_precision_decision(os_rows, doc)
    return {
        "schema_version": 2,
        "opensanctions": os_rows,
        "national": national if isinstance(national, dict) else {},
        "identity": ident,
        "opensanctions_precision": prec,
    }


def source_coverage_from_hits(hits_json: Any) -> tuple[list[str], dict[str, bool]]:
    urls = extract_source_urls(hits_json)
    labels: list[str] = [label for _, label in OS_LIST_META]
    coverage = {
        "colombia": False,
        "onu": False,
        "ofac": False,
        "europea": False,
        "otras": False,
    }
    colombia_markers = (
        ".gov.co",
        ".co/",
        "colombia",
        "policia.gov.co",
        "procuraduria.gov.co",
        "fiscalia.gov.co",
        "ramajudicial.gov.co",
        "supersociedades.gov.co",
        "dian.gov.co",
        "rues.org.co",
    )
    european_markers = (
        "europa.eu",
        "eu sanctions",
        "european union",
        "ofsi",
        "gov.uk",
        "hmt-sanctions",
        "fiu.net",
        "consilium.europa.eu",
    )
    for raw in urls:
        low = raw.lower()
        if any(marker in low for marker in colombia_markers):
            continue
        if "un.org" in low or "unitednations" in low:
            coverage["onu"] = True
            continue
        if "ofac" in low or "treasury.gov" in low:
            coverage["ofac"] = True
            continue
        if any(marker in low for marker in european_markers):
            coverage["europea"] = True
            continue
        coverage["otras"] = True

    national = national_sources_from_hits(hits_json)
    if national:
        coverage["colombia"] = colombia_coverage_from_national(national)
        for key, label in NATIONAL_LIST_META:
            item = national.get(key)
            status = str((item or {}).get("status") or "").strip().lower() if isinstance(item, dict) else ""
            if status == "omitido":
                continue
            if label not in labels:
                labels.append(label)
    elif isinstance(hits_json, list):
        for raw in urls:
            low = raw.lower()
            if any(marker in low for marker in colombia_markers):
                if "Colombia (fuentes locales/relacionadas)" not in labels:
                    labels.append("Colombia (fuentes locales/relacionadas)")
                coverage["colombia"] = True
                break
    return labels, coverage


def national_status_label(row: dict[str, Any] | None) -> str:
    if not isinstance(row, dict):
        return "NO CONSULTADO"
    status = str(row.get("status") or "").strip().lower()
    mensaje = str(row.get("mensaje") or "").strip()
    if status == "hit":
        return f"COINCIDENCIA{f': {mensaje}' if mensaje else ''}"
    if status == "clean":
        return f"SIN COINCIDENCIAS{f': {mensaje}' if mensaje else ''}"
    if status == "omitido":
        return mensaje or "NO APLICA"
    if status == "error_fuente":
        return f"FUENTE NO DISPONIBLE{f': {mensaje}' if mensaje else ''}"
    return mensaje or "NO CONSULTADO"
