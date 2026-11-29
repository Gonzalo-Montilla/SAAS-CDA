"""
Motor interno SARLAFT para detección automática de operación inusual.

Este módulo evalúa patrones por tenant y documento (cliente, pagador, propietario)
sobre los casos SARLAFT generados en cobro.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sarlaft_audit_log import SarlaftAuditLog
from app.models.sarlaft_case import SarlaftCase
from app.models.sarlaft_case_party import SarlaftCaseParty
from app.models.sarlaft_intercda_signal import SarlaftIntercdaSignal

PARTY_ROLES = ("cliente", "pagador", "propietario")


@dataclass
class _RuleStats:
    total_ops: int
    cash_ops: int
    distinct_placas: int
    window_days: int


@dataclass
class _IntercdaRuleStats:
    total_ops: int
    cash_ops: int
    distinct_placas: int
    distinct_tenants: int
    window_days: int
    doc_hash: str


def _as_naive_utc(value: datetime | None) -> datetime:
    when = value or datetime.utcnow()
    if when.tzinfo is not None:
        return when.astimezone(timezone.utc).replace(tzinfo=None)
    return when


def _normalize_document_number(raw_doc_number: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", (raw_doc_number or "").strip().upper())
    return cleaned


def _collect_docs(*groups: str | list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for group in groups:
        values = group if isinstance(group, list) else [group]
        for raw in values:
            norm = _normalize_document_number(str(raw or ""))
            if norm and norm not in seen:
                seen.add(norm)
                out.append(norm)
    return out


def _doc_sql():
    return func.regexp_replace(func.upper(SarlaftCaseParty.doc_number), "[^A-Z0-9]", "", "g")


def _query_stats_by_document(
    db: Session,
    *,
    tenant_id: UUID | None,
    doc_numbers: list[str],
    window_days: int,
    now_dt: datetime,
) -> _RuleStats:
    norms = _collect_docs(doc_numbers)
    if not norms:
        return _RuleStats(total_ops=0, cash_ops=0, distinct_placas=0, window_days=window_days)
    start_dt = now_dt - timedelta(days=max(1, int(window_days)))
    q = (
        db.query(SarlaftCase, SarlaftCaseParty)
        .join(
            SarlaftCaseParty,
            (SarlaftCaseParty.case_id == SarlaftCase.id)
            & (SarlaftCaseParty.tenant_id == SarlaftCase.tenant_id),
        )
        .filter(
            SarlaftCase.created_at >= start_dt,
            SarlaftCaseParty.role.in_(list(PARTY_ROLES)),
            _doc_sql().in_(norms),
        )
    )
    if tenant_id is not None:
        q = q.filter(SarlaftCase.tenant_id == tenant_id)
    rows: list[tuple[SarlaftCase, SarlaftCaseParty]] = q.all()
    case_seen: set[UUID] = set()
    cash_ops = 0
    placas: set[str] = set()
    for case_row, party_row in rows:
        if case_row.id in case_seen:
            continue
        case_seen.add(case_row.id)
        if (case_row.payment_method or "").strip().lower() in {"efectivo", "mixto"}:
            cash_ops += 1
        meta = party_row.metadata_json if isinstance(party_row.metadata_json, dict) else {}
        plate = str(meta.get("placa") or "").strip().upper()
        if plate:
            placas.add(plate)
    return _RuleStats(
        total_ops=len(case_seen),
        cash_ops=cash_ops,
        distinct_placas=len(placas),
        window_days=window_days,
    )


def _build_doc_hash(normalized_doc_number: str) -> str:
    pepper = (settings.SARLAFT_INTERCDA_DOC_HASH_PEPPER or "").strip()
    payload = f"{pepper}:{normalized_doc_number}" if pepper else normalized_doc_number
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _parse_intercda_windows() -> list[int]:
    raw = (settings.SARLAFT_INTERCDA_WINDOWS_DAYS or "").strip()
    if not raw:
        return [30, 90, 365]
    windows: list[int] = []
    for token in raw.split(","):
        val = token.strip()
        if not val:
            continue
        try:
            parsed = int(val)
        except ValueError:
            continue
        if parsed <= 0:
            continue
        windows.append(parsed)
    if not windows:
        return [30, 90, 365]
    return sorted(set(windows))


def _query_intercda_stats_by_document(
    db: Session,
    *,
    doc_number: str,
    window_days: int,
    now_dt: datetime,
) -> _IntercdaRuleStats:
    stats = _query_stats_by_document(
        db,
        tenant_id=None,
        doc_numbers=[doc_number],
        window_days=window_days,
        now_dt=now_dt,
    )
    start_dt = now_dt - timedelta(days=max(1, int(window_days)))
    norms = _collect_docs(doc_number)
    tenant_ids: set[UUID] = set()
    if norms:
        rows = (
            db.query(SarlaftCase.tenant_id)
            .join(
                SarlaftCaseParty,
                (SarlaftCaseParty.case_id == SarlaftCase.id)
                & (SarlaftCaseParty.tenant_id == SarlaftCase.tenant_id),
            )
            .filter(
                SarlaftCase.created_at >= start_dt,
                SarlaftCaseParty.role.in_(list(PARTY_ROLES)),
                _doc_sql().in_(norms),
            )
            .distinct()
            .all()
        )
        tenant_ids = {row[0] for row in rows if row and row[0]}
    normalized = _normalize_document_number(doc_number)
    return _IntercdaRuleStats(
        total_ops=stats.total_ops,
        cash_ops=stats.cash_ops,
        distinct_placas=stats.distinct_placas,
        distinct_tenants=len(tenant_ids),
        window_days=window_days,
        doc_hash=_build_doc_hash(normalized),
    )


def _human_message(rule_code: str, *, metrics: dict) -> str:
    ops = int(metrics.get("total_ops") or 0)
    placas = int(metrics.get("distinct_placas") or 0)
    window = int(metrics.get("window_days") or 0)
    cash_ops = int(metrics.get("cash_ops") or 0)
    cash_ratio = float(metrics.get("cash_ratio") or 0)
    amount = metrics.get("cash_amount_cop")
    threshold = metrics.get("cash_threshold_cop")
    if rule_code.startswith("FREQ_EXCESIVA"):
        return (
            f"En los últimos {window} días hay {ops} trámites y {placas} placas distintas "
            "con este documento."
        )
    if rule_code == "USO_INTENSIVO_EFECTIVO":
        pct = int(round(cash_ratio * 100))
        return (
            f"En los últimos {window} días, {cash_ops} de {ops} trámites ({pct}%) se pagaron "
            "en efectivo o mixto."
        )
    if rule_code == "EFECTIVO_UMBRAL":
        return (
            f"El efectivo de este cobro ({amount} COP) supera el umbral configurado "
            f"({threshold} COP)."
        )
    if rule_code == "ALERTA_REINCIDENTE":
        prev = int(metrics.get("previous_alerts") or 0)
        return f"Este documento ya tuvo {prev} alerta(s) interna(s) en los últimos 365 días."
    return str(metrics.get("reason") or rule_code)


def _recent_rule_exists(
    db: Session,
    *,
    tenant_id: UUID,
    rule_code: str,
    docs: list[str],
    hours: int,
    now_dt: datetime,
) -> bool:
    norms = set(_collect_docs(docs))
    if not norms:
        return False
    threshold_dt = now_dt - timedelta(hours=max(1, int(hours)))
    rows = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
            SarlaftAuditLog.created_at >= threshold_dt,
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .limit(300)
        .all()
    )
    for row in rows:
        payload = row.after_json if isinstance(row.after_json, dict) else {}
        if str(payload.get("rule_code") or "") != rule_code:
            continue
        hit_doc = _normalize_document_number(
            str(payload.get("cliente_doc_number") or payload.get("doc_number") or "")
        )
        if hit_doc and hit_doc in norms:
            return True
    return False


def _count_previous_alerts(
    db: Session,
    *,
    tenant_id: UUID,
    docs: list[str],
    now_dt: datetime,
    window_days: int = 365,
) -> int:
    norms = set(_collect_docs(docs))
    if not norms:
        return 0
    threshold_dt = now_dt - timedelta(days=max(1, int(window_days)))
    rows = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
            SarlaftAuditLog.created_at >= threshold_dt,
        )
        .limit(500)
        .all()
    )
    count = 0
    for row in rows:
        payload = row.after_json if isinstance(row.after_json, dict) else {}
        hit_doc = _normalize_document_number(
            str(payload.get("cliente_doc_number") or payload.get("doc_number") or "")
        )
        if hit_doc and hit_doc in norms:
            count += 1
    return count


def _maybe_append_alert(
    alerts: list[dict],
    db: Session,
    *,
    tenant_id: UUID,
    docs: list[str],
    now_dt: datetime,
    rule_code: str,
    alert_level: str,
    reason: str,
    window_days: int,
    metrics: dict,
) -> None:
    cooldown_hours = int(settings.SARLAFT_UNUSUAL_RULE_COOLDOWN_HOURS or 24)
    if _recent_rule_exists(
        db,
        tenant_id=tenant_id,
        rule_code=rule_code,
        docs=docs,
        hours=cooldown_hours,
        now_dt=now_dt,
    ):
        return
    payload_metrics = dict(metrics)
    payload_metrics["window_days"] = window_days
    alerts.append(
        {
            "operation_classification": "operacion_inusual",
            "rule_code": rule_code,
            "alert_level": alert_level,
            "reason": reason,
            "message": _human_message(rule_code, metrics=payload_metrics),
            "window_days": window_days,
            "metrics": payload_metrics,
        }
    )


def evaluate_unusual_operation_rules(
    db: Session,
    *,
    tenant_id: UUID,
    cliente_doc_number: str,
    extra_doc_numbers: list[str] | None = None,
    cash_amount_cop: Decimal | None = None,
    cash_threshold_cop: Decimal | None = None,
    now_dt: datetime | None = None,
) -> list[dict]:
    """
    Evalúa reglas automáticas de operación inusual por documento.
    Retorna una lista de alertas explicables para registrar en auditoría.
    """
    docs = _collect_docs(cliente_doc_number, extra_doc_numbers or [])
    if not docs:
        return []
    when = _as_naive_utc(now_dt)
    alerts: list[dict] = []
    critical_n = int(settings.SARLAFT_UNUSUAL_CRITICAL_COUNT_THRESHOLD or 10)

    freq_windows = (
        (
            "FREQ_EXCESIVA_7D",
            7,
            int(settings.SARLAFT_UNUSUAL_FREQ_7D_THRESHOLD or 3),
            int(settings.SARLAFT_UNUSUAL_FREQ_7D_PLACAS_THRESHOLD or 2),
        ),
        (
            "FREQ_EXCESIVA_30D",
            30,
            int(settings.SARLAFT_UNUSUAL_FREQ_30D_THRESHOLD or 3),
            int(settings.SARLAFT_UNUSUAL_FREQ_30D_PLACAS_THRESHOLD or 3),
        ),
        (
            "FREQ_EXCESIVA",
            int(settings.SARLAFT_UNUSUAL_FREQ_WINDOW_DAYS or 365),
            int(settings.SARLAFT_UNUSUAL_FREQ_THRESHOLD or 4),
            int(settings.SARLAFT_UNUSUAL_FREQ_DISTINCT_PLACAS_THRESHOLD or 4),
        ),
    )
    for rule_code, window_days, ops_th, placas_th in freq_windows:
        stats = _query_stats_by_document(
            db,
            tenant_id=tenant_id,
            doc_numbers=docs,
            window_days=window_days,
            now_dt=when,
        )
        if stats.total_ops >= ops_th and stats.distinct_placas >= placas_th:
            level = "critica" if stats.total_ops >= critical_n else "media"
            _maybe_append_alert(
                alerts,
                db,
                tenant_id=tenant_id,
                docs=docs,
                now_dt=when,
                rule_code=rule_code,
                alert_level=level,
                reason="frecuencia_excesiva_fraccionamiento",
                window_days=stats.window_days,
                metrics={
                    "total_ops": stats.total_ops,
                    "distinct_placas": stats.distinct_placas,
                    "freq_threshold": ops_th,
                    "placas_threshold": placas_th,
                },
            )

    cash_stats = _query_stats_by_document(
        db,
        tenant_id=tenant_id,
        doc_numbers=docs,
        window_days=int(settings.SARLAFT_UNUSUAL_CASH_WINDOW_DAYS or 365),
        now_dt=when,
    )
    cash_count_th = int(settings.SARLAFT_UNUSUAL_CASH_COUNT_THRESHOLD or 4)
    cash_ratio_th = float(settings.SARLAFT_UNUSUAL_CASH_RATIO_THRESHOLD or 0.7)
    cash_ratio = (cash_stats.cash_ops / cash_stats.total_ops) if cash_stats.total_ops > 0 else 0.0
    if cash_stats.cash_ops >= cash_count_th and cash_ratio >= cash_ratio_th:
        level = "critica" if cash_stats.cash_ops >= critical_n else "media"
        _maybe_append_alert(
            alerts,
            db,
            tenant_id=tenant_id,
            docs=docs,
            now_dt=when,
            rule_code="USO_INTENSIVO_EFECTIVO",
            alert_level=level,
            reason="uso_intensivo_efectivo",
            window_days=cash_stats.window_days,
            metrics={
                "total_ops": cash_stats.total_ops,
                "cash_ops": cash_stats.cash_ops,
                "cash_ratio": round(cash_ratio, 4),
                "cash_threshold": cash_count_th,
                "cash_ratio_threshold": cash_ratio_th,
            },
        )

    threshold_cop = Decimal(str(cash_threshold_cop or 0))
    amount_cop = Decimal(str(cash_amount_cop or 0))
    if threshold_cop > 0 and amount_cop >= threshold_cop:
        _maybe_append_alert(
            alerts,
            db,
            tenant_id=tenant_id,
            docs=docs,
            now_dt=when,
            rule_code="EFECTIVO_UMBRAL",
            alert_level="media",
            reason="efectivo_sobre_umbral",
            window_days=1,
            metrics={
                "cash_amount_cop": str(amount_cop),
                "cash_threshold_cop": str(threshold_cop),
            },
        )

    previous = _count_previous_alerts(db, tenant_id=tenant_id, docs=docs, now_dt=when)
    if previous >= 1:
        _maybe_append_alert(
            alerts,
            db,
            tenant_id=tenant_id,
            docs=docs,
            now_dt=when,
            rule_code="ALERTA_REINCIDENTE",
            alert_level="media",
            reason="alerta_reincidente",
            window_days=365,
            metrics={"previous_alerts": previous},
        )

    return alerts


def evaluate_intercda_activity_rules(
    db: Session,
    *,
    cliente_doc_number: str,
    now_dt: datetime | None = None,
) -> list[dict]:
    """
    Evalúa señal inter-CDA con anonimización por hash de documento.
    Retorna solo métricas agregadas, sin datos de identificación en claro.
    """
    if not bool(settings.SARLAFT_INTERCDA_ENABLED):
        return []
    doc_normalized = _normalize_document_number(cliente_doc_number or "")
    if not doc_normalized:
        return []
    when = _as_naive_utc(now_dt)
    min_tenants = int(settings.SARLAFT_INTERCDA_MIN_DISTINCT_TENANTS or 2)
    min_total_ops = int(settings.SARLAFT_INTERCDA_MIN_TOTAL_OPS or 4)
    min_cash_ratio = float(settings.SARLAFT_INTERCDA_MIN_CASH_RATIO or 0.6)

    alerts: list[dict] = []
    for window_days in _parse_intercda_windows():
        stats = _query_intercda_stats_by_document(
            db,
            doc_number=cliente_doc_number,
            window_days=window_days,
            now_dt=when,
        )
        if stats.total_ops <= 0:
            continue
        cash_ratio = (stats.cash_ops / stats.total_ops) if stats.total_ops > 0 else 0.0
        if (
            stats.distinct_tenants >= min_tenants
            and stats.total_ops >= min_total_ops
            and cash_ratio >= min_cash_ratio
        ):
            critical_by_count = stats.total_ops >= int(settings.SARLAFT_UNUSUAL_CRITICAL_COUNT_THRESHOLD or 10)
            critical_by_tenants = stats.distinct_tenants >= max(min_tenants + 1, 3)
            level = "critica" if (critical_by_count or critical_by_tenants) else "media"
            metrics = {
                "total_ops": stats.total_ops,
                "cash_ops": stats.cash_ops,
                "cash_ratio": round(cash_ratio, 4),
                "distinct_tenants": stats.distinct_tenants,
                "distinct_placas": stats.distinct_placas,
                "min_distinct_tenants": min_tenants,
                "min_total_ops": min_total_ops,
                "min_cash_ratio": min_cash_ratio,
            }
            alerts.append(
                {
                    "operation_classification": "operacion_inusual",
                    "rule_code": "INTERCDA_INUSUAL_ACTIVITY",
                    "alert_level": level,
                    "reason": "actividad_intercda_inusual",
                    "message": (
                        f"El mismo documento aparece en {stats.distinct_tenants} CDA "
                        f"con {stats.total_ops} trámites en {stats.window_days} días."
                    ),
                    "window_days": stats.window_days,
                    "doc_hash": stats.doc_hash,
                    "metrics": metrics,
                }
            )
    return alerts


def should_emit_intercda_signal(
    db: Session,
    *,
    tenant_id: UUID,
    doc_hash: str,
    window_days: int,
    now_dt: datetime | None = None,
) -> bool:
    """
    Evita ruido por duplicidad: respeta ventana de cooldown por tenant/hash/regla.
    """
    cooldown_hours = int(settings.SARLAFT_INTERCDA_ALERT_COOLDOWN_HOURS or 72)
    ref_dt = _as_naive_utc(now_dt)
    threshold_dt = ref_dt - timedelta(hours=max(1, cooldown_hours))
    latest = (
        db.query(SarlaftIntercdaSignal)
        .filter(
            SarlaftIntercdaSignal.tenant_id == tenant_id,
            SarlaftIntercdaSignal.doc_hash == doc_hash,
            SarlaftIntercdaSignal.window_days == int(window_days),
            SarlaftIntercdaSignal.created_at >= threshold_dt,
        )
        .order_by(SarlaftIntercdaSignal.created_at.desc())
        .first()
    )
    return latest is None


def register_intercda_signal(
    db: Session,
    *,
    tenant_id: UUID,
    source_case_id: UUID | None,
    doc_hash: str,
    window_days: int,
    alert_level: str,
    reason: str,
    metrics: dict,
) -> SarlaftIntercdaSignal:
    row = SarlaftIntercdaSignal(
        tenant_id=tenant_id,
        source_case_id=source_case_id,
        doc_hash=doc_hash,
        window_days=int(window_days),
        alert_level=(alert_level or "media").strip().lower() or "media",
        reason=(reason or "actividad_intercda_inusual").strip()[:80],
        metrics_json=metrics or {},
    )
    db.add(row)
    return row
