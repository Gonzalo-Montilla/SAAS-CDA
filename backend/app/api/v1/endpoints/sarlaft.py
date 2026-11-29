"""
Endpoints SARLAFT (Sprint 1).
"""
from collections import defaultdict, deque
from datetime import datetime
from decimal import Decimal
from typing import Any
import hashlib
import html
import io
import csv
import time
from urllib.parse import quote, urlparse
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user, require_sarlaft_enabled_for_tenant
from app.core.sucursal_scope import assert_sucursal_in_tenant
from app.core.config import settings
from app.integrations.opensanctions import OpenSanctionsError, open_sanctions_match
from app.integrations.coresoft_http import CoreSoftError, coresoft_enabled
from app.integrations.coresoft_sarlaft import consultar_cedula, consultar_listas_nacionales, consultar_rues
from app.models.sarlaft_case import SarlaftCase
from app.models.sarlaft_case_party import SarlaftCaseParty
from app.models.sarlaft_audit_log import SarlaftAuditLog
from app.models.sarlaft_manual_check import SarlaftManualCheck
from app.models.sarlaft_sirel_report import SarlaftSirelReport
from app.models.sarlaft_batch_job import SarlaftBatchJob
from app.models.sarlaft_batch_row import SarlaftBatchRow
from app.models.sarlaft_profile import SarlaftProfile
from app.models.sucursal import Sucursal
from app.models.tenant import Tenant
from app.models.usuario import RolEnum, Usuario
from app.schemas.sarlaft import (
    SarlaftCertificateVerificationResponse,
    SarlaftInternalAlertDecisionRequest,
    SarlaftInternalAlertResponse,
    SarlaftListMatch,
    SarlaftSirelQueueItem,
    SarlaftSirelMarkReportedRequest,
    SarlaftBatchJobResponse,
    SarlaftBatchRowResponse,
    SarlaftCaseCreate,
    SarlaftCaseResponse,
    SarlaftCaseSummaryResponse,
    SarlaftCasePartyResponse,
    SarlaftIdentityLookupRequest,
    SarlaftIdentityLookupResponse,
    SarlaftManualCheckCreate,
    SarlaftManualCheckResponse,
    SarlaftProfilePatch,
    SarlaftProfileResponse,
    SarlaftScreeningRequest,
    SarlaftScreeningResponse,
    SarlaftScreeningHit,
    SarlaftSubjectExpedienteResponse,
    SarlaftSubjectCaseItem,
    SarlaftSubjectManualCheckItem,
    SarlaftSubjectAlertItem,
    SarlaftSubjectDocumentItem,
)
from app.utils.archivo_fiscal_pdf import guardar_pdf_archivo_fiscal
from app.utils.sarlaft_batch_csv import parse_sarlaft_batch_csv
from app.utils.sarlaft_certificate_pdf import build_sarlaft_manual_certificate_pdf
from app.utils.sarlaft_expediente_pdf import build_sarlaft_expediente_template_pdf
from app.services.sarlaft_audit import log_sarlaft_event
from app.services.sarlaft_hits import (
    build_stored_hits,
    classify_combined_risk,
    extract_source_urls,
    identity_from_hits,
    list_match_summaries,
    manual_consult_concept,
    opensanctions_precision_decision,
    usable_doc_number,
    national_hit_count,
    national_sources_from_hits,
    national_unavailable_labels,
    resolve_batch_subject_type,
    source_coverage_from_hits,
    upgrade_risk_level,
)
from app.services.sarlaft_intercda_async import process_due_intercda_jobs
from app.services.sarlaft_national_async import process_due_national_jobs

router = APIRouter(dependencies=[Depends(require_sarlaft_enabled_for_tenant)])
public_router = APIRouter()

_IDENTITY_LOOKUP_HITS: dict[str, deque[float]] = defaultdict(deque)


def _ensure_profile(db: Session, tenant_id: UUID) -> SarlaftProfile:
    profile = db.query(SarlaftProfile).filter(SarlaftProfile.tenant_id == tenant_id).first()
    if profile:
        return profile
    profile = SarlaftProfile(
        tenant_id=tenant_id,
        enabled=True,
        mode="manual",
        cash_threshold_cop=Decimal("0"),
        api_trigger_mode="risk_only",
        api_fallback_to_manual=True,
    )
    db.add(profile)
    db.flush()
    return profile


def _assert_sarlaft_editor(current_user: Usuario) -> None:
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para configurar SARLAFT.",
        )


def _map_screening_hits(raw_results: list[dict]) -> list[SarlaftScreeningHit]:
    out: list[SarlaftScreeningHit] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        props = item.get("properties")
        source_url = None
        if isinstance(props, dict):
            urls = props.get("sourceUrl") or props.get("website")
            if isinstance(urls, list) and urls:
                source_url = str(urls[0])
        out.append(
            SarlaftScreeningHit(
                entity_id=item.get("id"),
                caption=item.get("caption"),
                schema=item.get("schema"),
                score=float(item.get("score")) if item.get("score") is not None else None,
                topics=item.get("topics") or [],
                first_seen=item.get("first_seen"),
                last_seen=item.get("last_seen"),
                source_url=source_url,
            )
        )
    return out


def _classify_screening(dataset: str, hits: list[SarlaftScreeningHit], threshold: float) -> tuple[str, str, bool]:
    """Compat: el corte de precisión usa opensanctions_precision_decision sobre el JSON crudo."""
    raw = [{"score": h.score, "properties": {}} for h in hits]
    auto_red = float(settings.OPENSANCTIONS_AUTO_RED_SCORE_THRESHOLD or 0.95)
    decision = opensanctions_precision_decision(raw, None, name_threshold=threshold, auto_red_threshold=auto_red)
    return _precision_to_screening_tuple(decision, dataset)


def _precision_to_screening_tuple(decision: dict, dataset: str | None = None) -> tuple[str, str, bool]:
    risk = str(decision.get("risk_level") or "verde").strip().lower() or "verde"
    reason = str(decision.get("reason") or "")
    if risk == "rojo":
        return (
            "rojo",
            "Coincidencia de identidad en listas. Documentar DDI y valorar ROS.",
            True,
        )
    if risk == "amarillo":
        return (
            "amarillo",
            "El documento coincide con una lista. El oficial debe abrir DDI.",
            True,
        )
    if reason == "homonimo_sin_documento":
        return (
            "verde",
            "Nombre parecido, sin el mismo documento. No abre DDI automática. El oficial puede revisarlo en la consulta.",
            False,
        )
    _ = dataset
    return ("verde", "Sin coincidencias relevantes. Continuar flujo normal.", False)


def _sarlaft_result_label(risk_level: str) -> str:
    lv = (risk_level or "").strip().lower()
    if lv == "rojo":
        return "RECHAZADO"
    if lv == "amarillo":
        return "REQUIERE INFORMACION ADICIONAL"
    return "FAVORABLE"


def _sarlaft_certificate_verification_html(
    *,
    payload: SarlaftCertificateVerificationResponse,
    org_name: str | None,
) -> str:
    e = html.escape
    ok = payload.valido
    badge_bg = "#dcfce7" if ok else "#fee2e2"
    badge_fg = "#166534" if ok else "#991b1b"
    badge_tx = "Certificado verificado" if ok else "No es posible verificar este certificado"
    org = e((org_name or "").strip()) if org_name else e(payload.tenant_slug or "")
    code = e(payload.certificate_code)
    detail_err = e((payload.detail or "").strip()) if (not ok and payload.detail) else ""

    info_html = ""
    if ok:
        generated = payload.generated_at.strftime("%d/%m/%Y %H:%M:%S") if payload.generated_at else "N/D"
        info_html = f"""
        <dl class="grid">
          <dt>Organización</dt><dd>{org}</dd>
          <dt>Código certificado</dt><dd><code>{code}</code></dd>
          <dt>Consulta manual</dt><dd><code>{e(str(payload.manual_check_id or 'N/D'))}</code></dd>
          <dt>Generado</dt><dd>{e(generated)}</dd>
          <dt>Sujeto</dt><dd>{e(payload.full_name or 'N/D')}</dd>
          <dt>Documento</dt><dd>{e(((payload.doc_type or 'N/D') + ' ' + (payload.doc_number or '')).strip())}</dd>
          <dt>Nivel de riesgo</dt><dd>{e((payload.risk_level or 'N/D').upper())}</dd>
          <dt>Resultado</dt><dd>{e(payload.result_label or 'N/D')}</dd>
        </dl>
        """

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>CDASOFT · Verificación SARLAFT</title>
  <style>
    body {{
      margin: 0;
      padding: 24px;
      font-family: Inter, Arial, sans-serif;
      background: #f8fbff;
      color: #0f172a;
    }}
    .card {{
      max-width: 860px;
      margin: 0 auto;
      background: #fff;
      border: 1px solid #d9e2ef;
      border-radius: 16px;
      padding: 20px;
      box-shadow: 0 10px 30px -18px rgba(15, 23, 42, 0.35);
    }}
    .badge {{
      display: inline-block;
      background: {badge_bg};
      color: {badge_fg};
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 700;
      margin-bottom: 14px;
    }}
    h1 {{ font-size: 18px; margin: 0 0 14px 0; color: #0a1d3d; }}
    .grid {{
      display: grid;
      grid-template-columns: 190px 1fr;
      gap: 8px 10px;
      font-size: 14px;
    }}
    dt {{ color: #64748b; font-weight: 600; }}
    dd {{ margin: 0; }}
    code {{
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 1px 6px;
      font-size: 12px;
      word-break: break-all;
    }}
    .err {{ color: #991b1b; font-size: 14px; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{e(badge_tx)}</div>
    <h1>Verificación pública de certificado SARLAFT</h1>
    {f'<p class="err">{detail_err}</p>' if detail_err else ''}
    {info_html}
  </div>
</body>
</html>"""


def _run_opensanctions_screening(
    *,
    schema: str,
    full_name: str,
    document_number: str | None = None,
    id_number: str | None = None,
    tax_number: str | None = None,
    registration_number: str | None = None,
    birth_date: str | None = None,
    nationality: str | None = None,
    jurisdiction: str | None = None,
    country: str | None = None,
    dataset: str | None = None,
    algorithm: str | None = None,
    limit: int | None = None,
) -> tuple[dict, list[SarlaftScreeningHit], float, str, str, bool]:
    screening = open_sanctions_match(
        schema=schema,
        full_name=full_name,
        document_number=document_number,
        id_number=id_number,
        tax_number=tax_number,
        registration_number=registration_number,
        birth_date=birth_date,
        nationality=nationality,
        jurisdiction=jurisdiction,
        country=country,
        dataset=dataset,
        algorithm=algorithm,
        limit=limit,
    )
    raw_results = screening.get("results") or []
    raw_list = raw_results if isinstance(raw_results, list) else []
    source_labels, source_coverage = _source_coverage_from_hits(raw_list)
    hits = _map_screening_hits(raw_list)
    threshold = float(settings.OPENSANCTIONS_ALERT_SCORE_THRESHOLD or 0.75)
    auto_red = float(settings.OPENSANCTIONS_AUTO_RED_SCORE_THRESHOLD or 0.95)
    consulted = (
        usable_doc_number(id_number)
        or usable_doc_number(tax_number)
        or usable_doc_number(document_number)
        or None
    )
    decision = opensanctions_precision_decision(
        raw_list,
        consulted,
        name_threshold=threshold,
        auto_red_threshold=auto_red,
    )
    risk_level, recommended_action, alert = _precision_to_screening_tuple(
        decision,
        str(screening.get("dataset") or dataset or "default"),
    )
    return screening, hits, threshold, risk_level, recommended_action, alert


def _build_case_response(
    db: Session,
    case: SarlaftCase,
    parties: list[SarlaftCaseParty],
) -> SarlaftCaseResponse:
    cliente = next((p for p in parties if (p.role or "").strip().lower() == "cliente"), None)
    if not cliente and parties:
        cliente = parties[0]
    meta = cliente.metadata_json if (cliente and isinstance(cliente.metadata_json, dict)) else {}
    sede_nombre = None
    if case.sede_id:
        sede = (
            db.query(Sucursal)
            .filter(Sucursal.id == case.sede_id, Sucursal.tenant_id == case.tenant_id)
            .first()
        )
        if sede:
            sede_nombre = sede.nombre
    return SarlaftCaseResponse(
        **{
            "id": case.id,
            "tenant_id": case.tenant_id,
            "sede_id": case.sede_id,
            "sede_nombre": sede_nombre,
            "operacion_ref": case.operacion_ref,
            "status": case.status,
            "risk_level": case.risk_level,
            "risk_score": case.risk_score,
            "transaction_amount_cop": case.transaction_amount_cop,
            "cash_amount_cop": case.cash_amount_cop,
            "payment_method": case.payment_method,
            "vehiculo_id": str(meta.get("vehiculo_id") or "").strip() or None,
            "placa": str(meta.get("placa") or "").strip() or None,
            "tipo_vehiculo": str(meta.get("tipo_vehiculo") or "").strip() or None,
            "cliente_doc_type": cliente.doc_type if cliente else None,
            "cliente_doc_number": cliente.doc_number if cliente else None,
            "cliente_full_name": cliente.full_name if cliente else None,
            "created_by_user_id": case.created_by_user_id,
            "linked_manual_check_id": getattr(case, "linked_manual_check_id", None),
            "created_at": case.created_at,
            "updated_at": case.updated_at,
            "parties": [SarlaftCasePartyResponse.model_validate(p) for p in parties],
        }
    )


def _create_screening_case_and_alert(
    db: Session,
    *,
    current_user: Usuario,
    risk_level: str,
    risk_score: Decimal,
    subject_type: str,
    full_name: str,
    doc_type: str | None,
    doc_number: str | None,
    email: str | None,
    phone: str | None,
    source_origin: str,
    rule_code: str,
    reason: str,
    entity_type: str,
    entity_id: UUID,
    extra_after: dict | None = None,
    operacion_prefix: str,
) -> tuple[UUID, UUID]:
    """Abre caso inusual + alerta con linked_case_id (consulta y lotes)."""
    alert_level = "critica" if risk_level == "rojo" else "media"
    case = SarlaftCase(
        tenant_id=current_user.tenant_id,
        sede_id=getattr(current_user, "sucursal_id", None),
        operacion_ref=f"{operacion_prefix}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{str(entity_id).split('-')[0].upper()}",
        status="in_review",
        risk_level=risk_level,
        risk_score=risk_score or Decimal("0"),
        transaction_amount_cop=Decimal("0"),
        cash_amount_cop=Decimal("0"),
        payment_method="otro",
        created_by_user_id=current_user.id,
    )
    db.add(case)
    db.flush()
    db.add(
        SarlaftCaseParty(
            case_id=case.id,
            tenant_id=current_user.tenant_id,
            role="cliente",
            doc_type=(doc_type or "CC").strip()[:20],
            doc_number=(doc_number or f"{operacion_prefix}-{str(entity_id)[:8]}").strip()[:40],
            full_name=(full_name or "Consulta SARLAFT").strip()[:220],
            email=email,
            phone=phone,
            metadata_json={"source": source_origin, **(extra_after or {})},
        )
    )
    after_json = {
        "source_origin": source_origin,
        "alert_level": alert_level,
        "operation_classification": "operacion_inusual",
        "rule_code": rule_code,
        "reason": reason,
        "risk_level": risk_level,
        "risk_score": str(risk_score or 0),
        "linked_case_id": str(case.id),
        "subject_type": subject_type,
        "doc_number": doc_number,
        **(extra_after or {}),
    }
    alert_row = log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="internal_alert_generated",
        entity_type=entity_type,
        entity_id=entity_id,
        after_json=after_json,
    )
    db.flush()
    return case.id, alert_row.id


def _alerts_related_to_manual_check(
    db: Session, *, tenant_id: UUID, row: SarlaftManualCheck
) -> list[SarlaftAuditLog]:
    """Alertas de consulta, cobro o lote ligadas a esta consulta o a su caso."""
    clauses = [
        SarlaftAuditLog.entity_id == row.id,
        SarlaftAuditLog.after_json["manual_check_id"].astext == str(row.id),
    ]
    if getattr(row, "source_case_id", None):
        clauses.append(SarlaftAuditLog.entity_id == row.source_case_id)
        clauses.append(SarlaftAuditLog.after_json["linked_case_id"].astext == str(row.source_case_id))
    return (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
            or_(*clauses),
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .all()
    )


def _manual_check_ddi_status(db: Session, *, tenant_id: UUID, row: SarlaftManualCheck) -> str:
    """none | open | justificada | sospechosa."""
    alerts = _alerts_related_to_manual_check(db, tenant_id=tenant_id, row=row)
    if not alerts:
        return "none"
    alert_ids = [a.id for a in alerts if a.id]
    reviews = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_reviewed",
            SarlaftAuditLog.entity_type == "internal_alert",
            SarlaftAuditLog.entity_id.in_(alert_ids),
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .all()
        if alert_ids
        else []
    )
    decisions: dict[UUID, str] = {}
    for review in reviews:
        if not review.entity_id or review.entity_id in decisions:
            continue
        meta = review.after_json if isinstance(review.after_json, dict) else {}
        decision = str(meta.get("decision") or "").strip().lower()
        if decision:
            decisions[review.entity_id] = decision
    if any(a.id not in decisions for a in alerts if a.id):
        return "open"
    if any(decisions.get(a.id) == "sospechosa" for a in alerts if a.id):
        return "sospechosa"
    if any(decisions.get(a.id) == "justificada" for a in alerts if a.id):
        return "justificada"
    return "none"


def _manual_check_has_open_ddi(db: Session, *, tenant_id: UUID, row: SarlaftManualCheck) -> bool:
    """True si hay alerta inusual sin decisión para esta consulta o su caso."""
    return _manual_check_ddi_status(db, tenant_id=tenant_id, row=row) == "open"


def _manual_check_blocks_certificate(db: Session, *, tenant_id: UUID, row: SarlaftManualCheck) -> str | None:
    status = _manual_check_ddi_status(db, tenant_id=tenant_id, row=row)
    if status == "open":
        return "Hay una DDI abierta. Ciérrala (justificada o sospechosa) antes de emitir el certificado."
    if status == "sospechosa":
        return "Esta consulta quedó como sospechosa. No se emite certificado; continúe por SIREL."
    return None


def _latest_alert_link_for_check(
    db: Session, *, tenant_id: UUID, row: SarlaftManualCheck
) -> tuple[UUID | None, UUID | None]:
    alerts = _alerts_related_to_manual_check(db, tenant_id=tenant_id, row=row)
    if not alerts:
        return None, getattr(row, "source_case_id", None)
    alert = alerts[0]
    meta = alert.after_json if isinstance(alert.after_json, dict) else {}
    linked = getattr(row, "source_case_id", None)
    raw = str(meta.get("linked_case_id") or "").strip()
    if raw:
        try:
            linked = UUID(raw)
        except ValueError:
            pass
    return alert.id, linked


def _latest_alert_for_case(db: Session, tenant_id: UUID, case_id: UUID) -> SarlaftAuditLog | None:
    return (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
            SarlaftAuditLog.entity_id == case_id,
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .first()
    )


def _latest_alert_review(db: Session, tenant_id: UUID, alert_id: UUID | None) -> SarlaftAuditLog | None:
    if not alert_id:
        return None
    return (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_reviewed",
            SarlaftAuditLog.entity_type == "internal_alert",
            SarlaftAuditLog.entity_id == alert_id,
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .first()
    )


def _latest_alerts_map_for_cases(db: Session, tenant_id: UUID, case_ids: list[UUID]) -> dict[UUID, SarlaftAuditLog]:
    if not case_ids:
        return {}
    rows = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
            SarlaftAuditLog.entity_id.in_(case_ids),
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .all()
    )
    out: dict[UUID, SarlaftAuditLog] = {}
    for row in rows:
        if row.entity_id and row.entity_id not in out:
            out[row.entity_id] = row
    return out


def _latest_reviews_map_for_alerts(db: Session, tenant_id: UUID, alert_ids: list[UUID]) -> dict[UUID, SarlaftAuditLog]:
    if not alert_ids:
        return {}
    rows = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == tenant_id,
            SarlaftAuditLog.action == "internal_alert_reviewed",
            SarlaftAuditLog.entity_type == "internal_alert",
            SarlaftAuditLog.entity_id.in_(alert_ids),
        )
        .order_by(SarlaftAuditLog.created_at.desc())
        .all()
    )
    out: dict[UUID, SarlaftAuditLog] = {}
    for row in rows:
        if row.entity_id and row.entity_id not in out:
            out[row.entity_id] = row
    return out


def _build_pre_ros_text(
    *,
    case: SarlaftCase,
    cliente: SarlaftCaseParty | None,
    alert_row: SarlaftAuditLog | None,
    review_row: SarlaftAuditLog | None,
) -> str:
    alert_meta = alert_row.after_json if (alert_row and isinstance(alert_row.after_json, dict)) else {}
    review_meta = review_row.after_json if (review_row and isinstance(review_row.after_json, dict)) else {}
    metrics = alert_meta.get("metrics") if isinstance(alert_meta.get("metrics"), dict) else {}
    lines: list[str] = [
        "PRE-ROS SARLAFT (Borrador para SIREL/UIAF)",
        f"Caso interno: {case.operacion_ref}",
        f"Fecha caso: {case.created_at.strftime('%Y-%m-%d %H:%M:%S') if case.created_at else 'N/D'}",
        f"Clasificación: {str(alert_meta.get('operation_classification') or '').strip() or 'operacion_sospechosa'}",
        f"Nivel de riesgo: {case.risk_level}",
        f"Score riesgo: {float(case.risk_score or 0):.2f}",
        f"Monto operación (COP): {float(case.transaction_amount_cop or 0):,.2f}",
        f"Monto efectivo (COP): {float(case.cash_amount_cop or 0):,.2f}",
        f"Método de pago: {case.payment_method}",
    ]
    if cliente:
        lines.extend(
            [
                f"Sujeto principal: {cliente.full_name}",
                f"Documento: {(cliente.doc_type or '').strip()} {(cliente.doc_number or '').strip()}".strip(),
                f"Correo: {(cliente.email or '').strip() or 'N/D'}",
                f"Teléfono: {(cliente.phone or '').strip() or 'N/D'}",
            ]
        )
    reason = str(alert_meta.get("reason") or "").strip()
    if reason:
        lines.append(f"Motivo de alerta interna: {reason}")
    rule_code = str(alert_meta.get("rule_code") or "").strip()
    if rule_code:
        lines.append(f"Regla interna: {rule_code}")
    if metrics:
        lines.append("Métricas relevantes:")
        for k, v in metrics.items():
            lines.append(f"- {k}: {v}")
    decision = str(review_meta.get("decision") or "").strip()
    if decision:
        lines.append(f"Decisión oficial: {decision}")
    notes = str(review_meta.get("notes") or "").strip()
    if notes:
        lines.append(f"Notas oficial: {notes}")
    ddi_fields = [
        ("Declaración origen de fondos", str(review_meta.get("funds_source_declaration") or "").strip()),
        ("Soporte actividad económica", str(review_meta.get("economic_activity_support") or "").strip()),
        ("Entrevista cajero", str(review_meta.get("cashier_interview") or "").strip()),
    ]
    for label, value in ddi_fields:
        if value:
            lines.append(f"{label}: {value}")
    refs = review_meta.get("support_refs")
    if isinstance(refs, list) and refs:
        lines.append("Referencias de soporte:")
        for ref in refs:
            r = str(ref or "").strip()
            if r:
                lines.append(f"- {r}")
    return "\n".join(lines)


def _extract_source_urls_from_hits(hits_raw) -> list[str]:
    return extract_source_urls(hits_raw)


def _source_coverage_from_hits(hits_raw) -> tuple[list[str], dict[str, bool]]:
    return source_coverage_from_hits(hits_raw)


def _public_certificate_verify_url(tenant_slug: str, cert_code: str) -> str:
    """URL del QR: sitio público (front). Nunca ngrok ni localhost."""
    front = (settings.FRONTEND_URL or "").strip().rstrip("/")
    back = (settings.BACKEND_PUBLIC_BASE_URL or "").strip().rstrip("/")
    if "->" in back:
        back = back.split("->", 1)[0].strip().rstrip("/")

    def usable(url: str) -> bool:
        low = (url or "").lower()
        if not url.startswith(("http://", "https://")):
            return False
        if "ngrok" in low:
            return False
        host = (urlparse(url).hostname or "").lower()
        if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
            return False
        if host.endswith(".local"):
            return False
        return True

    if usable(front):
        base = front
    elif usable(back):
        base = back
    else:
        base = "https://www.cdasoft.com"
    return f"{base}/sarlaft/verificar/{quote(tenant_slug or '', safe='')}/{quote(cert_code or '', safe='')}"


def _rate_limit_identity_lookup(tenant_id: UUID) -> None:
    now = time.time()
    window = 60.0
    max_n = int(settings.SARLAFT_IDENTITY_LOOKUP_MAX_PER_MINUTE or 20)
    bucket = _IDENTITY_LOOKUP_HITS[str(tenant_id)]
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    if len(bucket) >= max_n:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas consultas de identidad. Espera un minuto e inténtalo de nuevo.",
        )
    bucket.append(now)


def _empty_national_sources(message: str) -> dict:
    now = datetime.utcnow().isoformat(timespec="seconds")
    return {
        key: {
            "fuente": key,
            "status": "error_fuente",
            "hit": False,
            "mensaje": message,
            "nombre": None,
            "consulted_at": now,
            "cached": False,
        }
        for key in ("policia", "procuraduria", "contraloria")
    }


def _text_or_none(value: Any) -> str | None:
    raw = str(value or "").strip()
    return raw or None


def _match_context_for_alert(
    db: Session,
    *,
    tenant_id: UUID,
    case: SarlaftCase | None,
    meta: dict,
) -> dict[str, Any]:
    """Cliente/pagador consultado vs nombres que trajo la lista (incluye alertas ya generadas)."""
    role = str(meta.get("role") or "cliente").strip().lower() or "cliente"
    if role not in {"cliente", "pagador"}:
        role = "cliente"
    check: SarlaftManualCheck | None = None
    manual_id_raw = str(meta.get("manual_check_id") or "").strip()
    if manual_id_raw:
        try:
            check = (
                db.query(SarlaftManualCheck)
                .filter(
                    SarlaftManualCheck.id == UUID(manual_id_raw),
                    SarlaftManualCheck.tenant_id == tenant_id,
                )
                .first()
            )
        except ValueError:
            check = None
    if check is None and case and getattr(case, "linked_manual_check_id", None):
        check = (
            db.query(SarlaftManualCheck)
            .filter(
                SarlaftManualCheck.id == case.linked_manual_check_id,
                SarlaftManualCheck.tenant_id == tenant_id,
            )
            .first()
        )
    party: SarlaftCaseParty | None = None
    if case:
        party = (
            db.query(SarlaftCaseParty)
            .filter(
                SarlaftCaseParty.case_id == case.id,
                SarlaftCaseParty.tenant_id == tenant_id,
                SarlaftCaseParty.role == role,
            )
            .first()
        )
        if party is None:
            party = (
                db.query(SarlaftCaseParty)
                .filter(
                    SarlaftCaseParty.case_id == case.id,
                    SarlaftCaseParty.tenant_id == tenant_id,
                )
                .first()
            )
    ident = identity_from_hits(check.hits_json) if check else None
    ident = ident if isinstance(ident, dict) else {}
    full_name = (
        _text_or_none(ident.get("full_name"))
        or (party.full_name if party else None)
        or (check.full_name if check else None)
        or _text_or_none(meta.get("consulted_full_name") or meta.get("cliente_full_name"))
    )
    doc_type = (
        _text_or_none(ident.get("doc_type"))
        or (party.doc_type if party else None)
        or (check.doc_type if check else None)
        or _text_or_none(meta.get("consulted_doc_type") or meta.get("cliente_doc_type"))
    )
    doc_number = (
        _text_or_none(ident.get("doc_number"))
        or (party.doc_number if party else None)
        or (check.doc_number if check else None)
        or _text_or_none(
            meta.get("consulted_doc_number")
            or meta.get("cliente_doc_number")
            or meta.get("doc_number")
        )
    )
    if role == "pagador" and party:
        full_name = party.full_name or full_name
        doc_type = party.doc_type or doc_type
        doc_number = party.doc_number or doc_number
    matches = list_match_summaries(check.hits_json, pagador=(role == "pagador")) if check else []
    if not matches and isinstance(meta.get("list_matches"), list):
        matches = [row for row in meta["list_matches"] if isinstance(row, dict) and row.get("caption")]
    return {
        "consulted_full_name": full_name,
        "consulted_doc_type": doc_type,
        "consulted_doc_number": doc_number,
        "consulted_role": role,
        "list_matches": [SarlaftListMatch(**row) if not isinstance(row, SarlaftListMatch) else row for row in matches],
    }


def _manual_check_response(
    row: SarlaftManualCheck,
    *,
    alert_id: UUID | None = None,
    case_id: UUID | None = None,
    ddi_status: str = "none",
) -> SarlaftManualCheckResponse:
    source_labels, source_coverage = _source_coverage_from_hits(row.hits_json)
    national = national_sources_from_hits(row.hits_json)
    unavailable = national_unavailable_labels(national)
    display_risk = (row.risk_level or "verde").strip().lower() or "verde"
    if display_risk not in {"verde", "amarillo", "rojo"}:
        display_risk = "verde"
    concept, action, vinc = manual_consult_concept(
        display_risk,
        source_coverage,
        unavailable=unavailable,
    )
    payload = SarlaftManualCheckResponse.model_validate(row).model_dump()
    payload["risk_level"] = display_risk
    if display_risk == "verde":
        payload["alert"] = False
    payload["source_labels"] = source_labels
    payload["source_coverage"] = source_coverage
    payload["national_sources"] = national
    payload["identity"] = identity_from_hits(row.hits_json)
    payload["concept_label"] = concept
    payload["recommended_action"] = action
    payload["vinculante_hit"] = vinc
    payload["coverage_incomplete"] = bool(unavailable)
    payload["unavailable_sources"] = unavailable
    payload["retry_hint"] = (
        "Reconsultar en 15–30 minutos, cuando la fuente se restablezca."
        if unavailable
        else None
    )
    payload["ddi_status"] = ddi_status if ddi_status in {"open", "justificada", "sospechosa"} else "none"
    payload["alert_id"] = alert_id if display_risk != "verde" or payload["ddi_status"] != "none" else None
    payload["case_id"] = case_id if display_risk != "verde" or payload["ddi_status"] != "none" else None
    payload["list_matches"] = list_match_summaries(row.hits_json)
    return SarlaftManualCheckResponse(**payload)


def _batch_job_response(job: SarlaftBatchJob) -> SarlaftBatchJobResponse:
    return SarlaftBatchJobResponse.model_validate(job)


def _batch_row_response(
    row: SarlaftBatchRow,
    *,
    alert_id: UUID | None = None,
    ddi_status: str = "none",
    list_matches: list | None = None,
) -> SarlaftBatchRowResponse:
    payload = SarlaftBatchRowResponse.model_validate(row).model_dump()
    payload["source_labels"] = (
        [str(x) for x in row.source_labels_json if isinstance(x, str)]
        if isinstance(row.source_labels_json, list)
        else []
    )
    raw_cov = row.source_coverage_json if isinstance(row.source_coverage_json, dict) else {}
    coverage = {
        str(k): bool(v)
        for k, v in raw_cov.items()
        if k in {"colombia", "onu", "ofac", "europea", "otras", "incomplete"}
    }
    unavailable = raw_cov.get("unavailable")
    unavailable_list = [str(x) for x in unavailable] if isinstance(unavailable, list) else []
    concept, _, _ = manual_consult_concept(
        row.risk_level or "verde",
        coverage,
        unavailable=unavailable_list,
    )
    payload["source_coverage"] = coverage
    payload["coverage_incomplete"] = bool(raw_cov.get("incomplete") or unavailable_list)
    payload["unavailable_sources"] = unavailable_list
    payload["concept_label"] = concept
    payload["alert_id"] = alert_id
    payload["ddi_status"] = ddi_status if ddi_status in {"open", "justificada", "sospechosa"} else "none"
    payload["list_matches"] = list_matches or []
    return SarlaftBatchRowResponse(**payload)


def _run_batch_job_sync(db: Session, *, job: SarlaftBatchJob, current_user: Usuario) -> None:
    job.status = "processing"
    job.started_at = datetime.utcnow()
    db.flush()
    rows = (
        db.query(SarlaftBatchRow)
        .filter(
            SarlaftBatchRow.tenant_id == current_user.tenant_id,
            SarlaftBatchRow.batch_job_id == job.id,
        )
        .order_by(SarlaftBatchRow.row_index.asc())
        .all()
    )
    for row in rows:
        try:
            doc_type_norm = (row.doc_type or "").strip().upper() or None
            subject_type = resolve_batch_subject_type(row.subject_type, doc_type_norm)
            row.subject_type = subject_type
            payload = SarlaftManualCheckCreate(
                subject_type=subject_type,  # type: ignore[arg-type]
                full_name=(row.full_name or "").strip(),
                doc_type=doc_type_norm,
                doc_number=(row.doc_number or "").strip() or None,
                email=(row.email or "").strip() or None,
                phone=(row.phone or "").strip() or None,
                dataset=job.dataset if job.dataset in {"default", "sanctions"} else "sanctions",
                algorithm="best",
                limit=5,
            )
            is_juridica = payload.subject_type == "juridica"
            doc_type_norm = (payload.doc_type or "").strip().upper()
            doc_number_norm = (payload.doc_number or "").strip() or None
            id_number = doc_number_norm if not is_juridica else None
            tax_number = doc_number_norm if is_juridica else None
            registration_number = doc_number_norm if is_juridica and doc_type_norm != "NIT" else None
            screening, hits, _, risk_level, _, _ = _run_opensanctions_screening(
                schema="Company" if is_juridica else "Person",
                full_name=payload.full_name,
                document_number=doc_number_norm,
                id_number=id_number,
                tax_number=tax_number,
                registration_number=registration_number,
                dataset=payload.dataset,
                algorithm=payload.algorithm,
                limit=payload.limit,
            )
            max_score = max((h.score or 0.0) for h in hits) if hits else 0.0
            national_sources: dict = {}
            national_hits = 0
            if doc_number_norm:
                try:
                    national_report = consultar_listas_nacionales(
                        doc_number_norm,
                        doc_type=doc_type_norm,
                        subject_type=payload.subject_type,
                    )
                    if isinstance(national_report.get("sources"), dict):
                        national_sources = national_report["sources"]
                    national_hits = national_hit_count(national_sources)
                except CoreSoftError as exc:
                    national_sources = _empty_national_sources(str(exc)[:300])
            risk_level = classify_combined_risk(os_risk_level=risk_level, national_sources=national_sources)
            alert = risk_level in {"amarillo", "rojo"}
            if risk_level == "rojo":
                max_score = max(max_score, 1.0)
            stored_hits = build_stored_hits(
                opensanctions=screening.get("results") if isinstance(screening.get("results"), list) else [],
                national=national_sources,
                identity={
                    "full_name": payload.full_name.strip(),
                    "doc_type": doc_type_norm or None,
                    "doc_number": doc_number_norm,
                    "email": (payload.email or "").strip().lower() or None,
                    "phone": (payload.phone or "").strip() or None,
                },
            )
            unavailable = national_unavailable_labels(national_sources)
            source_labels, source_coverage = _source_coverage_from_hits(stored_hits)
            source_coverage = {
                **source_coverage,
                "incomplete": bool(unavailable),
                "unavailable": unavailable,
            }
            manual_row = SarlaftManualCheck(
                tenant_id=current_user.tenant_id,
                created_by_user_id=current_user.id,
                subject_type=payload.subject_type,
                full_name=payload.full_name.strip(),
                doc_type=doc_type_norm or None,
                doc_number=doc_number_norm,
                email=(payload.email or "").strip().lower() or None,
                phone=(payload.phone or "").strip() or None,
                dataset=payload.dataset,
                algorithm=payload.algorithm,
                risk_level=risk_level,
                risk_score=Decimal(str(round(max_score * 100, 2))),
                alert=bool(alert),
                hits_count=len(hits) + national_hits,
                hits_json=stored_hits,
            )
            db.add(manual_row)
            db.flush()
            row.status = "ok"
            row.risk_level = risk_level
            row.hits_count = len(hits) + national_hits
            row.alert = bool(alert)
            row.source_labels_json = source_labels
            row.source_coverage_json = source_coverage
            row.error_detail = None
            row.created_manual_check_id = manual_row.id
            if risk_level in {"amarillo", "rojo"}:
                case_id, _alert_id = _create_screening_case_and_alert(
                    db,
                    current_user=current_user,
                    risk_level=risk_level,
                    risk_score=manual_row.risk_score or Decimal("0"),
                    subject_type=payload.subject_type,
                    full_name=payload.full_name.strip(),
                    doc_type=doc_type_norm or None,
                    doc_number=doc_number_norm,
                    email=(payload.email or "").strip().lower() or None,
                    phone=(payload.phone or "").strip() or None,
                    source_origin="lote",
                    rule_code="BATCH_SCREENING",
                    reason="resultado_consulta_lote",
                    entity_type="batch_row",
                    entity_id=row.id,
                    extra_after={
                        "hits_count": len(hits) + national_hits,
                        "batch_job_id": str(job.id),
                        "batch_row_id": str(row.id),
                        "manual_check_id": str(manual_row.id),
                    },
                    operacion_prefix="LOT",
                )
                manual_row.source_case_id = case_id
                case_row = db.query(SarlaftCase).filter(SarlaftCase.id == case_id).first()
                if case_row:
                    case_row.linked_manual_check_id = manual_row.id
            job.success_records += 1
            if risk_level == "rojo":
                job.rojo_records += 1
            elif risk_level == "amarillo":
                job.amarillo_records += 1
            else:
                job.verde_records += 1
        except Exception as exc:
            row.status = "error"
            row.error_detail = str(exc)[:2000]
            job.error_records += 1
        finally:
            job.processed_records += 1
            db.flush()
    job.status = "completed_with_errors" if job.error_records > 0 else "completed"
    job.finished_at = datetime.utcnow()
    db.flush()


@router.get("/profile", response_model=SarlaftProfileResponse)
def get_sarlaft_profile(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    profile = _ensure_profile(db, current_user.tenant_id)
    db.commit()
    db.refresh(profile)
    return profile


@router.patch("/profile", response_model=SarlaftProfileResponse)
def patch_sarlaft_profile(
    payload: SarlaftProfilePatch,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _assert_sarlaft_editor(current_user)
    profile = _ensure_profile(db, current_user.tenant_id)
    before = {
        "enabled": bool(profile.enabled),
        "mode": str(profile.mode),
        "cash_threshold_cop": str(profile.cash_threshold_cop or 0),
        "api_trigger_mode": str(profile.api_trigger_mode),
        "api_provider": profile.api_provider,
        "api_fallback_to_manual": bool(profile.api_fallback_to_manual),
    }
    data = payload.model_dump(exclude_unset=True)
    if "enabled" in data and data["enabled"] is not None:
        profile.enabled = bool(data["enabled"])
    if "mode" in data and data["mode"] is not None:
        profile.mode = data["mode"]
    if "cash_threshold_cop" in data and data["cash_threshold_cop"] is not None:
        profile.cash_threshold_cop = data["cash_threshold_cop"]
    if "api_trigger_mode" in data and data["api_trigger_mode"] is not None:
        profile.api_trigger_mode = data["api_trigger_mode"]
    if "api_provider" in data:
        profile.api_provider = (data["api_provider"] or "").strip() or None
    if "api_fallback_to_manual" in data and data["api_fallback_to_manual"] is not None:
        profile.api_fallback_to_manual = bool(data["api_fallback_to_manual"])

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="profile_updated",
        entity_type="profile",
        entity_id=profile.id,
        before_json=before,
        after_json={
            "enabled": bool(profile.enabled),
            "mode": str(profile.mode),
            "cash_threshold_cop": str(profile.cash_threshold_cop or 0),
            "api_trigger_mode": str(profile.api_trigger_mode),
            "api_provider": profile.api_provider,
            "api_fallback_to_manual": bool(profile.api_fallback_to_manual),
        },
    )
    db.commit()
    db.refresh(profile)
    return profile


@router.post("/screening/opensanctions", response_model=SarlaftScreeningResponse)
def screening_opensanctions(
    payload: SarlaftScreeningRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para ejecutar screening SARLAFT.",
        )
    try:
        screening, hits, threshold, risk_level, recommended_action, alert = _run_opensanctions_screening(
            schema=payload.schema,
            full_name=payload.full_name,
            document_number=payload.document_number,
            birth_date=payload.birth_date,
            nationality=payload.nationality,
            country=payload.nationality,
            dataset=payload.dataset,
            algorithm=payload.algorithm,
            limit=payload.limit,
        )
    except OpenSanctionsError as exc:
        log_sarlaft_event(
            db,
            tenant_id=current_user.tenant_id,
            actor_user=current_user,
            action="opensanctions_screening_failed",
            entity_type="screening",
            entity_id=None,
            after_json={
                "error": str(exc),
                "full_name": payload.full_name,
                "dataset": payload.dataset,
            },
        )
        try:
            db.commit()
        except Exception:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error OpenSanctions: {str(exc)}",
        ) from exc

    raw_results = screening.get("results") or []
    source_labels, source_coverage = _source_coverage_from_hits(
        raw_results if isinstance(raw_results, list) else []
    )

    case_id = payload.case_id
    if case_id and payload.persist_in_case:
        case = (
            db.query(SarlaftCase)
            .filter(SarlaftCase.id == case_id, SarlaftCase.tenant_id == current_user.tenant_id)
            .first()
        )
        if not case:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Caso SARLAFT no encontrado para aplicar clasificación.",
            )
        max_score = max((h.score or 0.0) for h in hits) if hits else 0.0
        case.risk_level = upgrade_risk_level(case.risk_level, risk_level)
        incoming_score = Decimal(str(round(max_score * 100, 2)))
        if incoming_score > (case.risk_score or Decimal("0")):
            case.risk_score = incoming_score
        if case.risk_level == "rojo":
            case.status = "in_review"
        elif risk_level == "amarillo" and (case.status or "open") in {"open", "cleared"}:
            case.status = "in_review"

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="opensanctions_screening",
        entity_type="screening",
        entity_id=None,
        before_json=None,
        after_json={
            "provider": "opensanctions",
            "dataset": screening.get("dataset"),
            "algorithm": screening.get("algorithm"),
            "query_name": payload.full_name,
            "schema": payload.schema,
            "threshold": threshold,
            "hits_count": len(hits),
            "alert": alert,
            "risk_level": risk_level,
            "recommended_action": recommended_action,
            "source_labels": source_labels,
            "source_coverage": source_coverage,
            "case_id": str(case_id) if case_id else None,
        },
    )
    db.commit()

    return SarlaftScreeningResponse(
        provider="opensanctions",
        dataset=str(screening.get("dataset") or "default"),
        algorithm=str(screening.get("algorithm") or "best"),
        threshold=threshold,
        hits=hits,
        alert=alert,
        raw_count=len(raw_results) if isinstance(raw_results, list) else 0,
        risk_level=risk_level,  # verde | amarillo | rojo
        recommended_action=recommended_action,
        source_labels=source_labels,
        source_coverage=source_coverage,
        case_id=case_id,
    )


@router.post("/identity-lookup", response_model=SarlaftIdentityLookupResponse)
def lookup_sarlaft_identity(
    payload: SarlaftIdentityLookupRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para consultar identidad SARLAFT.",
        )
    _rate_limit_identity_lookup(current_user.tenant_id)
    if not coresoft_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La consulta de identidad no está habilitada (CoreSoft).",
        )
    try:
        if payload.subject_type == "juridica":
            data = consultar_rues(payload.doc_number)
        else:
            data = consultar_cedula(payload.doc_number)
    except CoreSoftError as exc:
        log_sarlaft_event(
            db,
            tenant_id=current_user.tenant_id,
            actor_user=current_user,
            action="identity_lookup_failed",
            entity_type="identity_lookup",
            entity_id=None,
            after_json={"error": str(exc), "subject_type": payload.subject_type},
        )
        try:
            db.commit()
        except Exception:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    phone = str(data.get("celular") or data.get("telefono") or "").strip() or None
    email = str(data.get("email") or "").strip() or None
    economic = str(data.get("descripcion_ciiu") or data.get("ciiu") or "").strip() or None
    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="identity_lookup_ok",
        entity_type="identity_lookup",
        entity_id=None,
        after_json={
            "subject_type": payload.subject_type,
            "fuente": data.get("fuente"),
            "cached": bool(data.get("cached")),
            "encontrado": True,
        },
    )
    db.commit()
    return SarlaftIdentityLookupResponse(
        encontrado=True,
        subject_type=str(data.get("subject_type") or payload.subject_type),
        doc_type=str(data.get("doc_type") or payload.doc_type or "").strip() or None,
        doc_number=str(data.get("doc_number") or payload.doc_number).strip() or None,
        full_name=str(data.get("full_name") or "").strip() or None,
        email=email,
        phone=phone,
        economic_activity=economic,
        legal_representative=None,
        fecha_nacimiento=str(data.get("fecha_nacimiento") or "").strip() or None,
        fecha_expedicion=str(data.get("fecha_expedicion") or "").strip() or None,
        lugar_expedicion=str(data.get("lugar_expedicion") or "").strip() or None,
        lugar_nacimiento=str(data.get("lugar_nacimiento") or "").strip() or None,
        matricula=str(data.get("matricula") or "").strip() or None,
        camara=str(data.get("camara") or "").strip() or None,
        ciudad=str(data.get("ciudad") or data.get("camara") or "").strip() or None,
        estado=str(data.get("estado") or "").strip() or None,
        ciiu=str(data.get("descripcion_ciiu") or data.get("ciiu") or "").strip() or None,
        tipo_sociedad=str(data.get("tipo_sociedad") or "").strip() or None,
        cached=bool(data.get("cached")),
        fuente=str(data.get("fuente") or "coresoft"),
    )


@router.post("/manual-checks", response_model=SarlaftManualCheckResponse, status_code=status.HTTP_201_CREATED)
def create_sarlaft_manual_check(
    payload: SarlaftManualCheckCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para registrar consultas manuales SARLAFT.",
        )
    is_juridica = payload.subject_type == "juridica"
    schema = "Company" if is_juridica else "Person"
    doc_type_norm = (payload.doc_type or "").strip().upper()
    doc_number_norm = (payload.doc_number or "").strip() or None
    id_number = doc_number_norm if not is_juridica else None
    tax_number = doc_number_norm if is_juridica else None
    registration_number = doc_number_norm if is_juridica and doc_type_norm != "NIT" else None
    try:
        screening, hits, _, risk_level, _, alert = _run_opensanctions_screening(
            schema=schema,
            full_name=payload.full_name,
            document_number=doc_number_norm,
            id_number=id_number,
            tax_number=tax_number,
            registration_number=registration_number,
            birth_date=payload.birth_date,
            nationality=payload.nationality,
            jurisdiction=payload.nationality if is_juridica else None,
            country=payload.nationality,
            dataset=payload.dataset,
            algorithm=payload.algorithm,
            limit=payload.limit,
        )
    except OpenSanctionsError as exc:
        log_sarlaft_event(
            db,
            tenant_id=current_user.tenant_id,
            actor_user=current_user,
            action="manual_check_failed",
            entity_type="manual_check",
            entity_id=None,
            after_json={
                "error": str(exc),
                "full_name": payload.full_name,
                "subject_type": payload.subject_type,
                "dataset": payload.dataset,
            },
        )
        try:
            db.commit()
        except Exception:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error OpenSanctions: {str(exc)}",
        ) from exc

    max_score = max((h.score or 0.0) for h in hits) if hits else 0.0
    national_sources = _empty_national_sources("CoreSoft no consultado.")
    colombia_ok = False
    national_hits = 0
    try:
        national_report = consultar_listas_nacionales(
            doc_number_norm or "",
            doc_type=doc_type_norm,
            subject_type=payload.subject_type,
        )
        national_sources = national_report.get("sources") if isinstance(national_report.get("sources"), dict) else national_sources
        colombia_ok = bool(national_report.get("colombia_coverage"))
        national_hits = national_hit_count(national_sources)
    except CoreSoftError as exc:
        national_sources = _empty_national_sources(str(exc)[:300])
        colombia_ok = False

    risk_level = classify_combined_risk(os_risk_level=risk_level, national_sources=national_sources)
    alert = risk_level in {"amarillo", "rojo"}
    if risk_level == "rojo":
        max_score = max(max_score, 1.0)

    stored_hits = build_stored_hits(
        opensanctions=screening.get("results") if isinstance(screening.get("results"), list) else [],
        national=national_sources,
        identity={
            **(payload.identity_snapshot if isinstance(payload.identity_snapshot, dict) else {}),
            "full_name": payload.full_name.strip(),
            "doc_type": doc_type_norm or None,
            "doc_number": doc_number_norm,
            "email": (payload.email or "").strip().lower() or None,
            "phone": (payload.phone or "").strip() or None,
            "birth_date": (payload.birth_date or "").strip()
            or (payload.identity_snapshot or {}).get("fecha_nacimiento"),
            "economic_activity": (payload.economic_activity or "").strip() or None,
            "legal_representative": (payload.legal_representative or "").strip() or None,
        },
    )
    row = SarlaftManualCheck(
        tenant_id=current_user.tenant_id,
        created_by_user_id=current_user.id,
        subject_type=payload.subject_type,
        full_name=payload.full_name.strip(),
        doc_type=doc_type_norm or None,
        doc_number=doc_number_norm,
        email=(payload.email or "").strip().lower() or None,
        phone=(payload.phone or "").strip() or None,
        economic_activity=(payload.economic_activity or "").strip() or None,
        legal_representative=(payload.legal_representative or "").strip() or None,
        dataset=payload.dataset,
        algorithm=payload.algorithm,
        risk_level=risk_level,
        risk_score=Decimal(str(round(max_score * 100, 2))),
        alert=bool(alert),
        hits_count=len(hits) + national_hits,
        hits_json=stored_hits,
        notes=(payload.notes or "").strip() or None,
    )
    db.add(row)
    db.flush()

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="manual_check_created",
        entity_type="manual_check",
        entity_id=row.id,
        after_json={
            "subject_type": row.subject_type,
            "full_name": row.full_name,
            "doc_type": row.doc_type,
            "doc_number": row.doc_number,
            "email": row.email,
            "phone": row.phone,
            "dataset": row.dataset,
            "algorithm": row.algorithm,
            "risk_level": row.risk_level,
            "risk_score": str(row.risk_score),
            "hits_count": row.hits_count,
            "alert": row.alert,
            "national_hits": national_hits,
            "colombia_coverage": colombia_ok,
        },
    )
    alert_id = None
    case_id = None
    if row.risk_level in {"amarillo", "rojo"}:
        case_id, alert_id = _create_screening_case_and_alert(
            db,
            current_user=current_user,
            risk_level=row.risk_level,
            risk_score=row.risk_score or Decimal("0"),
            subject_type=row.subject_type,
            full_name=row.full_name,
            doc_type=row.doc_type,
            doc_number=row.doc_number,
            email=row.email,
            phone=row.phone,
            source_origin="manual",
            rule_code="MANUAL_SCREENING",
            reason="resultado_consulta_manual",
            entity_type="manual_check",
            entity_id=row.id,
            extra_after={"manual_check_id": str(row.id), "hits_count": row.hits_count},
            operacion_prefix="MAN",
        )
        row.source_case_id = case_id
        case_row = db.query(SarlaftCase).filter(SarlaftCase.id == case_id).first()
        if case_row:
            case_row.linked_manual_check_id = row.id
    db.commit()
    db.refresh(row)
    ddi_status = _manual_check_ddi_status(db, tenant_id=current_user.tenant_id, row=row)
    return _manual_check_response(row, alert_id=alert_id, case_id=case_id, ddi_status=ddi_status)


@router.get("/batch/template.csv")
def download_sarlaft_batch_template_csv(
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para descargar plantilla de lote SARLAFT.",
        )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["subject_type", "full_name", "doc_type", "doc_number", "email", "phone"])
    writer.writerow(["natural", "NOMBRE APELLIDO", "CC", "12345678", "correo@ejemplo.com", "3001234567"])
    writer.writerow(["juridica", "EMPRESA SAS", "NIT", "900123456", "cumplimiento@empresa.com", "6011234567"])
    content = output.getvalue().encode("utf-8")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sarlaft_lote_template.csv"'},
    )


@router.post("/batch/jobs", response_model=SarlaftBatchJobResponse, status_code=status.HTTP_201_CREATED)
def create_sarlaft_batch_job(
    file: UploadFile = File(...),
    dataset: str = Form(default="sanctions"),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para ejecutar lotes SARLAFT.",
        )
    ds = (dataset or "sanctions").strip().lower()
    if ds not in {"default", "sanctions"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dataset inválido para lote.")
    if not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Archivo inválido para lote.")
    file_bytes = file.file.read()
    rows, csv_error = parse_sarlaft_batch_csv(file_bytes)
    if csv_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=csv_error)
    job = SarlaftBatchJob(
        tenant_id=current_user.tenant_id,
        created_by_user_id=current_user.id,
        filename=(file.filename or "sarlaft_batch.csv")[:255],
        dataset=ds,
        status="queued",
        total_records=len(rows),
    )
    db.add(job)
    db.flush()
    for idx, item in enumerate(rows, start=1):
        row = SarlaftBatchRow(
            tenant_id=current_user.tenant_id,
            batch_job_id=job.id,
            row_index=idx,
            subject_type=(item.get("subject_type") or "").strip().lower() or None,
            full_name=(item.get("full_name") or "").strip() or None,
            doc_type=(item.get("doc_type") or "").strip().upper() or None,
            doc_number=(item.get("doc_number") or "").strip() or None,
            email=(item.get("email") or "").strip().lower() or None,
            phone=(item.get("phone") or "").strip() or None,
            status="pending",
        )
        db.add(row)
    db.flush()
    _run_batch_job_sync(db, job=job, current_user=current_user)
    db.commit()
    db.refresh(job)
    return _batch_job_response(job)


@router.get("/batch/jobs", response_model=list[SarlaftBatchJobResponse])
def list_sarlaft_batch_jobs(
    sede_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para listar lotes SARLAFT.",
        )
    q = db.query(SarlaftBatchJob).filter(SarlaftBatchJob.tenant_id == current_user.tenant_id)
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        q = q.join(Usuario, Usuario.id == SarlaftBatchJob.created_by_user_id).filter(Usuario.sucursal_id == sede_id)
    rows = q.order_by(SarlaftBatchJob.created_at.desc()).limit(limit).all()
    return [_batch_job_response(r) for r in rows]


@router.get("/batch/jobs/{job_id}/rows", response_model=list[SarlaftBatchRowResponse])
def list_sarlaft_batch_job_rows(
    job_id: UUID,
    sede_id: UUID | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para consultar detalle de lote SARLAFT.",
        )
    job = (
        db.query(SarlaftBatchJob)
        .filter(SarlaftBatchJob.id == job_id, SarlaftBatchJob.tenant_id == current_user.tenant_id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lote SARLAFT no encontrado.")
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        job_creator = (
            db.query(Usuario)
            .filter(
                Usuario.id == job.created_by_user_id,
                Usuario.tenant_id == current_user.tenant_id,
            )
            .first()
        )
        if not job_creator or job_creator.sucursal_id != sede_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lote SARLAFT no encontrado.")
    rows = (
        db.query(SarlaftBatchRow)
        .filter(
            SarlaftBatchRow.tenant_id == current_user.tenant_id,
            SarlaftBatchRow.batch_job_id == job.id,
        )
        .order_by(SarlaftBatchRow.row_index.asc())
        .limit(limit)
        .all()
    )
    out = []
    for r in rows:
        alert_id = None
        ddi_status = "none"
        row_matches: list = []
        if r.created_manual_check_id:
            check = (
                db.query(SarlaftManualCheck)
                .filter(
                    SarlaftManualCheck.id == r.created_manual_check_id,
                    SarlaftManualCheck.tenant_id == current_user.tenant_id,
                )
                .first()
            )
            if check:
                alert_id, _ = _latest_alert_link_for_check(db, tenant_id=current_user.tenant_id, row=check)
                ddi_status = _manual_check_ddi_status(db, tenant_id=current_user.tenant_id, row=check)
                row_matches = list_match_summaries(check.hits_json)
        out.append(_batch_row_response(r, alert_id=alert_id, ddi_status=ddi_status, list_matches=row_matches))
    return out


@router.get("/batch/jobs/{job_id}/rows.csv")
def download_sarlaft_batch_job_rows_csv(
    job_id: UUID,
    sede_id: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para exportar lote SARLAFT.",
        )
    job = (
        db.query(SarlaftBatchJob)
        .filter(SarlaftBatchJob.id == job_id, SarlaftBatchJob.tenant_id == current_user.tenant_id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lote SARLAFT no encontrado.")
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        job_creator = (
            db.query(Usuario)
            .filter(
                Usuario.id == job.created_by_user_id,
                Usuario.tenant_id == current_user.tenant_id,
            )
            .first()
        )
        if not job_creator or job_creator.sucursal_id != sede_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lote SARLAFT no encontrado.")
    rows = (
        db.query(SarlaftBatchRow)
        .filter(
            SarlaftBatchRow.tenant_id == current_user.tenant_id,
            SarlaftBatchRow.batch_job_id == job.id,
        )
        .order_by(SarlaftBatchRow.row_index.asc())
        .all()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "row_index",
            "subject_type",
            "full_name",
            "doc_type",
            "doc_number",
            "email",
            "phone",
            "status",
            "risk_level",
            "concepto",
            "hits_count",
            "alert",
            "hit_onu",
            "hit_ofac",
            "hit_europea",
            "colombia_completa",
            "consulta_incompleta",
            "fuentes_caidas",
            "error_detail",
            "manual_check_id",
        ]
    )
    for r in rows:
        coverage = r.source_coverage_json if isinstance(r.source_coverage_json, dict) else {}
        unavailable = coverage.get("unavailable")
        unavailable_list = [str(x) for x in unavailable] if isinstance(unavailable, list) else []
        concept, _, _ = manual_consult_concept(
            r.risk_level or "verde",
            {str(k): bool(v) for k, v in coverage.items() if k != "unavailable"},
            unavailable=unavailable_list,
        )
        writer.writerow(
            [
                r.row_index,
                r.subject_type or "",
                r.full_name or "",
                r.doc_type or "",
                r.doc_number or "",
                r.email or "",
                r.phone or "",
                r.status,
                r.risk_level or "",
                concept,
                r.hits_count,
                "si" if r.alert else "no",
                "si" if bool(coverage.get("onu")) else "no",
                "si" if bool(coverage.get("ofac")) else "no",
                "si" if bool(coverage.get("europea")) else "no",
                "si" if bool(coverage.get("colombia")) else "no",
                "si" if bool(coverage.get("incomplete") or unavailable_list) else "no",
                "; ".join(unavailable_list),
                r.error_detail or "",
                str(r.created_manual_check_id) if r.created_manual_check_id else "",
            ]
        )
    filename = f"sarlaft_lote_resultado_{job.id}.csv"
    return Response(
        content=output.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/intercda/process-pending")
def process_pending_intercda_signals(
    limit: int = Query(default=int(settings.SARLAFT_INTERCDA_ASYNC_BATCH_LIMIT or 200), ge=1, le=5000),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para procesar la cola inter-CDA.",
        )
    processed = process_due_intercda_jobs(db, limit=limit, tenant_id=current_user.tenant_id)
    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="intercda_queue_processed_manual",
        entity_type="intercda_job",
        after_json={"processed": int(processed), "limit": int(limit)},
    )
    db.commit()
    return {"success": True, "processed": int(processed), "limit": int(limit)}


@router.post("/national/process-pending")
def process_pending_national_screenings(
    limit: int = Query(default=int(settings.SARLAFT_NATIONAL_ASYNC_BATCH_LIMIT or 100), ge=1, le=2000),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para procesar la cola de listas nacionales.",
        )
    processed = process_due_national_jobs(db, limit=limit, tenant_id=current_user.tenant_id)
    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="national_queue_processed_manual",
        entity_type="national_job",
        after_json={"processed": int(processed), "limit": int(limit)},
    )
    db.commit()
    return {"success": True, "processed": int(processed), "limit": int(limit)}


@router.get("/manual-checks/{manual_check_id}/certificate")
def download_sarlaft_manual_check_certificate(
    manual_check_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para emitir certificados SARLAFT.",
        )
    row = (
        db.query(SarlaftManualCheck)
        .filter(SarlaftManualCheck.id == manual_check_id, SarlaftManualCheck.tenant_id == current_user.tenant_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consulta manual SARLAFT no encontrada.")
    cert_block = _manual_check_blocks_certificate(db, tenant_id=current_user.tenant_id, row=row)
    if cert_block:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=cert_block,
        )

    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado.")

    now = datetime.utcnow()
    cert_code = (row.certificate_code or "").strip()
    if not cert_code:
        cert_code = f"SAR-{str(current_user.tenant_id).split('-')[0].upper()}-{now.strftime('%Y%m%d%H%M%S')}-{str(row.id).split('-')[0].upper()}"
        row.certificate_code = cert_code

    verification_url = _public_certificate_verify_url(tenant.slug, cert_code)

    source_urls: list[str] = _extract_source_urls_from_hits(row.hits_json)
    national_sources = national_sources_from_hits(row.hits_json)
    identity_snapshot = identity_from_hits(row.hits_json)

    pdf_buffer = build_sarlaft_manual_certificate_pdf(
        tenant_nombre=tenant.nombre_comercial or tenant.nombre,
        tenant_nit=tenant.nit_cda,
        tenant_logo_url=tenant.logo_url,
        certificate_code=cert_code,
        verification_url=verification_url,
        manual_check_id=str(row.id),
        fecha_consulta=row.created_at,
        fecha_emision=now,
        full_name=row.full_name,
        subject_type=row.subject_type,
        doc_type=row.doc_type,
        doc_number=row.doc_number,
        email=row.email,
        phone=row.phone,
        economic_activity=row.economic_activity,
        legal_representative=row.legal_representative,
        dataset=row.dataset,
        algorithm=row.algorithm,
        risk_level=row.risk_level,
        risk_score=float(row.risk_score or 0),
        hits_count=int(row.hits_count or 0),
        source_urls=source_urls,
        national_sources=national_sources,
        identity_snapshot=identity_snapshot,
        hits_json=row.hits_json,
        performed_by_name=current_user.nombre_completo or current_user.email,
        performed_by_role=str(current_user.rol.value if hasattr(current_user.rol, "value") else current_user.rol),
        notes=row.notes,
    )
    content = pdf_buffer.getvalue()
    sha256_hex = hashlib.sha256(content).hexdigest()

    pdf_buffer_final = build_sarlaft_manual_certificate_pdf(
        tenant_nombre=tenant.nombre_comercial or tenant.nombre,
        tenant_nit=tenant.nit_cda,
        tenant_logo_url=tenant.logo_url,
        certificate_code=cert_code,
        verification_url=verification_url,
        manual_check_id=str(row.id),
        fecha_consulta=row.created_at,
        fecha_emision=now,
        full_name=row.full_name,
        subject_type=row.subject_type,
        doc_type=row.doc_type,
        doc_number=row.doc_number,
        email=row.email,
        phone=row.phone,
        economic_activity=row.economic_activity,
        legal_representative=row.legal_representative,
        dataset=row.dataset,
        algorithm=row.algorithm,
        risk_level=row.risk_level,
        risk_score=float(row.risk_score or 0),
        hits_count=int(row.hits_count or 0),
        source_urls=source_urls,
        national_sources=national_sources,
        identity_snapshot=identity_snapshot,
        hits_json=row.hits_json,
        performed_by_name=current_user.nombre_completo or current_user.email,
        performed_by_role=str(current_user.rol.value if hasattr(current_user.rol, "value") else current_user.rol),
        pdf_sha256_hex=sha256_hex,
        notes=row.notes,
    )
    final_content = pdf_buffer_final.getvalue()
    final_sha = hashlib.sha256(final_content).hexdigest()

    relpath, _ = guardar_pdf_archivo_fiscal(
        tenant_id=current_user.tenant_id,
        prefijo="sarlaft_cert",
        entity_id=row.id,
        pdf_bytes=final_content,
    )

    row.certificate_pdf_relpath = relpath
    row.certificate_pdf_sha256 = final_sha
    row.certificate_issued_at = now
    row.certificate_issued_by_user_id = current_user.id

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="manual_check_certificate_generated",
        entity_type="manual_check",
        entity_id=row.id,
        after_json={
            "certificate_code": cert_code,
            "certificate_pdf_relpath": relpath,
            "certificate_pdf_sha256": final_sha,
        },
    )
    db.commit()
    db.refresh(row)

    filename = f"sarlaft_certificado_{cert_code}.pdf"
    return Response(
        content=final_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Sarlaft-Certificate-Code": cert_code,
        },
    )


@router.get("/manual-checks", response_model=list[SarlaftManualCheckResponse])
def list_sarlaft_manual_checks(
    subject_type: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    sede_id: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para listar consultas manuales SARLAFT.",
        )
    q = db.query(SarlaftManualCheck).filter(SarlaftManualCheck.tenant_id == current_user.tenant_id)
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        q = q.join(Usuario, Usuario.id == SarlaftManualCheck.created_by_user_id).filter(Usuario.sucursal_id == sede_id)
    q = q.order_by(SarlaftManualCheck.created_at.desc())
    if subject_type:
        q = q.filter(SarlaftManualCheck.subject_type == subject_type.strip().lower())
    if risk_level:
        q = q.filter(SarlaftManualCheck.risk_level == risk_level.strip().lower())
    rows = q.limit(limit).all()
    out = []
    for r in rows:
        alert_id, case_id = _latest_alert_link_for_check(db, tenant_id=current_user.tenant_id, row=r)
        ddi_status = _manual_check_ddi_status(db, tenant_id=current_user.tenant_id, row=r)
        out.append(
            _manual_check_response(
                r,
                alert_id=alert_id,
                case_id=case_id or getattr(r, "source_case_id", None),
                ddi_status=ddi_status,
            )
        )
    return out


@public_router.get("/manual-checks/certificate/v/{tenant_slug}/{certificate_code}")
def verify_sarlaft_manual_certificate_by_path(
    request: Request,
    tenant_slug: str,
    certificate_code: str,
    vista: bool = Query(default=False, description="Si es true, devuelve HTML."),
    formato: str | None = Query(default=None, description="json o html.", max_length=12),
    db: Session = Depends(get_db),
):
    slug = (tenant_slug or "").strip()
    code = (certificate_code or "").strip()
    wants_html = bool(vista) or ((formato or "").strip().lower() == "html") or (
        "text/html" in (request.headers.get("accept") or "").lower()
    )

    if not slug or not code:
        payload = SarlaftCertificateVerificationResponse(
            tenant_slug=slug or None,
            certificate_code=code or "",
            valido=False,
            detail="Parámetros inválidos: indique organización y código.",
        )
        return HTMLResponse(content=_sarlaft_certificate_verification_html(payload=payload, org_name=None)) if wants_html else payload

    tenant = db.query(Tenant).filter(Tenant.slug == slug, Tenant.activo.is_(True)).first()
    if not tenant:
        tenant = db.query(Tenant).filter(Tenant.slug.ilike(slug), Tenant.activo.is_(True)).first()
    if not tenant:
        payload = SarlaftCertificateVerificationResponse(
            tenant_slug=slug,
            certificate_code=code,
            valido=False,
            detail="Organización no encontrada o inactiva.",
        )
        return HTMLResponse(content=_sarlaft_certificate_verification_html(payload=payload, org_name=None)) if wants_html else payload

    row = (
        db.query(SarlaftManualCheck)
        .filter(
            SarlaftManualCheck.tenant_id == tenant.id,
            SarlaftManualCheck.certificate_code == code,
        )
        .first()
    )
    if not row:
        payload = SarlaftCertificateVerificationResponse(
            tenant_slug=tenant.slug,
            certificate_code=code,
            valido=False,
            detail="No se encontró certificado SARLAFT para ese código.",
        )
        return HTMLResponse(content=_sarlaft_certificate_verification_html(payload=payload, org_name=tenant.nombre_comercial or tenant.nombre)) if wants_html else payload

    payload = SarlaftCertificateVerificationResponse(
        tenant_slug=tenant.slug,
        certificate_code=code,
        valido=True,
        generated_at=row.certificate_issued_at or row.created_at,
        manual_check_id=row.id,
        full_name=row.full_name,
        doc_type=row.doc_type,
        doc_number=row.doc_number,
        risk_level=row.risk_level,
        risk_score=row.risk_score,
        result_label=_sarlaft_result_label(row.risk_level),
        detail="Certificado válido.",
    )
    if wants_html:
        return HTMLResponse(
            content=_sarlaft_certificate_verification_html(payload=payload, org_name=tenant.nombre_comercial or tenant.nombre)
        )
    return payload


@router.get("/cases", response_model=list[SarlaftCaseSummaryResponse])
def list_sarlaft_cases(
    risk_level: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    sede_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para listar casos SARLAFT.",
        )
    q = (
        db.query(SarlaftCase)
        .filter(SarlaftCase.tenant_id == current_user.tenant_id)
        .order_by(SarlaftCase.created_at.desc())
    )
    if risk_level:
        q = q.filter(SarlaftCase.risk_level == risk_level.strip().lower())
    if status_filter:
        q = q.filter(SarlaftCase.status == status_filter.strip().lower())
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        q = q.filter(SarlaftCase.sede_id == sede_id)
    rows = q.limit(limit).all()
    case_ids = [r.id for r in rows]
    parties = []
    if case_ids:
        parties = (
            db.query(SarlaftCaseParty)
            .filter(
                SarlaftCaseParty.tenant_id == current_user.tenant_id,
                SarlaftCaseParty.case_id.in_(case_ids),
                SarlaftCaseParty.role == "cliente",
            )
            .all()
        )
    party_by_case_id: dict[UUID, SarlaftCaseParty] = {}
    for p in parties:
        # En caso de duplicidad histórica, nos quedamos con la primera coincidencia.
        if p.case_id not in party_by_case_id:
            party_by_case_id[p.case_id] = p

    check_ids = [r.linked_manual_check_id for r in rows if getattr(r, "linked_manual_check_id", None)]
    check_by_id: dict[UUID, SarlaftManualCheck] = {}
    if check_ids:
        checks = (
            db.query(SarlaftManualCheck)
            .filter(
                SarlaftManualCheck.tenant_id == current_user.tenant_id,
                SarlaftManualCheck.id.in_(check_ids),
            )
            .all()
        )
        check_by_id = {c.id: c for c in checks}

    out: list[SarlaftCaseSummaryResponse] = []
    for r in rows:
        party = party_by_case_id.get(r.id)
        meta = party.metadata_json if (party and isinstance(party.metadata_json, dict)) else {}
        check = check_by_id.get(r.linked_manual_check_id) if r.linked_manual_check_id else None
        matches = list_match_summaries(check.hits_json) if check else []
        top = matches[0] if matches else None
        out.append(
            SarlaftCaseSummaryResponse(
                id=r.id,
                operacion_ref=r.operacion_ref,
                status=r.status,
                risk_level=r.risk_level,
                risk_score=r.risk_score,
                payment_method=r.payment_method,
                transaction_amount_cop=r.transaction_amount_cop,
                cash_amount_cop=r.cash_amount_cop,
                placa=str(meta.get("placa") or "").strip() or None,
                tipo_vehiculo=str(meta.get("tipo_vehiculo") or "").strip() or None,
                cliente_doc_type=party.doc_type if party else None,
                cliente_doc_number=party.doc_number if party else None,
                cliente_full_name=party.full_name if party else None,
                created_at=r.created_at,
                list_match_caption=(str(top.get("caption") or "").strip() or None) if top else None,
                list_match_score_percent=(top.get("score_percent") if top else None),
            )
        )
    return out


@router.get("/alerts/internal", response_model=list[SarlaftInternalAlertResponse])
def list_sarlaft_internal_alerts(
    alert_level: str | None = Query(default=None),
    case_id: UUID | None = Query(default=None),
    sede_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para listar alertas internas SARLAFT.",
        )

    q = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == current_user.tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
        )
        .order_by(SarlaftAuditLog.created_at.desc())
    )
    if case_id:
        q = q.filter(SarlaftAuditLog.entity_id == case_id)
    rows = q.limit(limit).all()
    alert_ids = [r.id for r in rows]
    reviews = []
    if alert_ids:
        reviews = (
            db.query(SarlaftAuditLog)
            .filter(
                SarlaftAuditLog.tenant_id == current_user.tenant_id,
                SarlaftAuditLog.action == "internal_alert_reviewed",
                SarlaftAuditLog.entity_type == "internal_alert",
                SarlaftAuditLog.entity_id.in_(alert_ids),
            )
            .order_by(SarlaftAuditLog.created_at.desc())
            .all()
        )
    review_by_alert_id: dict[UUID, SarlaftAuditLog] = {}
    for rev in reviews:
        if rev.entity_id and rev.entity_id not in review_by_alert_id:
            review_by_alert_id[rev.entity_id] = rev

    normalized_filter = (alert_level or "").strip().lower()
    if normalized_filter == "alta":
        normalized_filter = "critica"

    items: list[SarlaftInternalAlertResponse] = []
    for row in rows:
        meta = row.after_json if isinstance(row.after_json, dict) else {}
        lv = str(meta.get("alert_level") or "").strip().lower()
        if normalized_filter and lv != normalized_filter:
            continue

        source_origin = str(meta.get("source_origin") or "").strip().lower() or "caso"
        linked_case_id_raw = str(meta.get("linked_case_id") or "").strip() or None
        resolved_case_id: UUID | None = None
        if source_origin == "caso":
            resolved_case_id = row.entity_id
        elif linked_case_id_raw:
            try:
                resolved_case_id = UUID(linked_case_id_raw)
            except ValueError:
                resolved_case_id = None

        case = None
        if resolved_case_id:
            if source_origin == "caso" or linked_case_id_raw:
                case = (
                    db.query(SarlaftCase)
                    .filter(
                        SarlaftCase.id == resolved_case_id,
                        SarlaftCase.tenant_id == current_user.tenant_id,
                    )
                    .first()
                )
        if sede_id:
            assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
            matches_sede = bool(case and case.sede_id == sede_id)
            if not matches_sede:
                if source_origin == "manual":
                    manual_check_id_raw = str(meta.get("manual_check_id") or "").strip()
                    if manual_check_id_raw:
                        try:
                            manual_row = (
                                db.query(SarlaftManualCheck)
                                .filter(
                                    SarlaftManualCheck.id == UUID(manual_check_id_raw),
                                    SarlaftManualCheck.tenant_id == current_user.tenant_id,
                                )
                                .first()
                            )
                            if manual_row:
                                creator = (
                                    db.query(Usuario)
                                    .filter(
                                        Usuario.id == manual_row.created_by_user_id,
                                        Usuario.tenant_id == current_user.tenant_id,
                                    )
                                    .first()
                                )
                                matches_sede = bool(creator and creator.sucursal_id == sede_id)
                        except ValueError:
                            matches_sede = False
                elif source_origin == "lote":
                    batch_row_id_raw = str(meta.get("batch_row_id") or "").strip()
                    if batch_row_id_raw:
                        try:
                            batch_row = (
                                db.query(SarlaftBatchRow)
                                .filter(
                                    SarlaftBatchRow.id == UUID(batch_row_id_raw),
                                    SarlaftBatchRow.tenant_id == current_user.tenant_id,
                                )
                                .first()
                            )
                            if batch_row:
                                batch_job = (
                                    db.query(SarlaftBatchJob)
                                    .filter(
                                        SarlaftBatchJob.id == batch_row.batch_job_id,
                                        SarlaftBatchJob.tenant_id == current_user.tenant_id,
                                    )
                                    .first()
                                )
                                if batch_job:
                                    creator = (
                                        db.query(Usuario)
                                        .filter(
                                            Usuario.id == batch_job.created_by_user_id,
                                            Usuario.tenant_id == current_user.tenant_id,
                                        )
                                        .first()
                                    )
                                    matches_sede = bool(creator and creator.sucursal_id == sede_id)
                        except ValueError:
                            matches_sede = False
            if not matches_sede:
                continue
        review = review_by_alert_id.get(row.id)
        review_meta = review.after_json if (review and isinstance(review.after_json, dict)) else {}
        decision_status = str(review_meta.get("decision") or "").strip().lower() or None
        operation_classification = str(meta.get("operation_classification") or "").strip() or None
        rule_code = str(meta.get("rule_code") or "").strip() or None
        reason = str(meta.get("reason") or "").strip() or None
        # Higiene de bandeja:
        # ocultar alertas "básicas" históricas sin decisión en casos VERDE
        # (ruido por pago en efectivo/mixto sin inusualidad real por regla).
        is_green_case = bool(case and (case.risk_level or "").strip().lower() == "verde")
        is_base_rule = (rule_code or "").strip().upper() in {"", "BASE"}
        is_legacy_payment_risk = (reason or "").strip().lower() in {
            "riesgo_amarillo_o_metodo_pago_riesgoso",
            "metodo_pago_riesgoso",
        }
        if not decision_status and is_green_case and is_base_rule and is_legacy_payment_risk:
            continue

        if decision_status == "sospechosa":
            operation_classification = "operacion_sospechosa"
        comparison = _match_context_for_alert(
            db,
            tenant_id=current_user.tenant_id,
            case=case,
            meta=meta,
        )
        items.append(
            SarlaftInternalAlertResponse(
                id=row.id,
                case_id=resolved_case_id,
                operacion_ref=case.operacion_ref if case else None,
                alert_level=lv or "media",
                source_origin=source_origin,
                operation_classification=operation_classification,
                rule_code=rule_code,
                reason=reason,
                metrics=meta.get("metrics") if isinstance(meta.get("metrics"), dict) else None,
                risk_level=case.risk_level if case else None,
                payment_method=str(meta.get("payment_method") or "").strip() or (case.payment_method if case else None),
                transaction_amount_cop=Decimal(str(meta.get("transaction_amount_cop"))) if meta.get("transaction_amount_cop") is not None else (case.transaction_amount_cop if case else None),
                cash_amount_cop=Decimal(str(meta.get("cash_amount_cop"))) if meta.get("cash_amount_cop") is not None else (case.cash_amount_cop if case else None),
                decision_status=decision_status,
                decision_notes=str(review_meta.get("notes") or "").strip() or None,
                reviewed_at=review.created_at if review else None,
                created_at=row.created_at,
                **comparison,
            )
        )
    return items


@router.get("/subjects/expediente", response_model=SarlaftSubjectExpedienteResponse)
def get_sarlaft_subject_expediente(
    doc_number: str = Query(..., min_length=3, max_length=60),
    doc_type: str | None = Query(default=None, min_length=1, max_length=20),
    sede_id: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para consultar expedientes SARLAFT.",
        )

    doc_number_norm = (doc_number or "").strip()
    if not doc_number_norm:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Documento inválido.")
    doc_type_norm = (doc_type or "").strip().upper() or None

    parties_q = (
        db.query(SarlaftCaseParty)
        .filter(
            SarlaftCaseParty.tenant_id == current_user.tenant_id,
            SarlaftCaseParty.doc_number == doc_number_norm,
        )
    )
    if doc_type_norm:
        parties_q = parties_q.filter(SarlaftCaseParty.doc_type == doc_type_norm)
    parties = parties_q.order_by(SarlaftCaseParty.created_at.desc()).all()

    party_case_ids = {p.case_id for p in parties if p.case_id}
    cases: list[SarlaftCase] = []
    if party_case_ids:
        cases_q = (
            db.query(SarlaftCase)
            .filter(
                SarlaftCase.tenant_id == current_user.tenant_id,
                SarlaftCase.id.in_(party_case_ids),
            )
            .order_by(SarlaftCase.created_at.desc())
        )
        if sede_id:
            assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
            cases_q = cases_q.filter(SarlaftCase.sede_id == sede_id)
        cases = cases_q.all()
    filtered_case_ids = {c.id for c in cases}
    filtered_parties = parties if not sede_id else [p for p in parties if p.case_id in filtered_case_ids]

    manual_q = (
        db.query(SarlaftManualCheck)
        .filter(
            SarlaftManualCheck.tenant_id == current_user.tenant_id,
            SarlaftManualCheck.doc_number == doc_number_norm,
        )
    )
    if doc_type_norm:
        manual_q = manual_q.filter(SarlaftManualCheck.doc_type == doc_type_norm)
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        manual_q = manual_q.join(Usuario, Usuario.id == SarlaftManualCheck.created_by_user_id).filter(Usuario.sucursal_id == sede_id)
    manual_checks = manual_q.order_by(SarlaftManualCheck.created_at.desc()).all()
    manual_check_ids = {m.id for m in manual_checks}

    alerts_q = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.tenant_id == current_user.tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
        )
        .order_by(SarlaftAuditLog.created_at.desc())
    )
    alerts = alerts_q.limit(500).all()
    relevant_alerts: list[SarlaftAuditLog] = []
    for alert in alerts:
        meta = alert.after_json if isinstance(alert.after_json, dict) else {}
        linked_case_id_raw = str(meta.get("linked_case_id") or "").strip()
        source_origin = str(meta.get("source_origin") or "").strip().lower() or "caso"
        meta_doc = str(meta.get("doc_number") or "").strip()
        case_hit = bool(alert.entity_id and alert.entity_id in filtered_case_ids)
        linked_case_hit = False
        if linked_case_id_raw:
            try:
                linked_case_hit = UUID(linked_case_id_raw) in filtered_case_ids
            except ValueError:
                linked_case_hit = False
        manual_hit = False
        manual_check_id_raw = str(meta.get("manual_check_id") or "").strip()
        if manual_check_id_raw:
            try:
                manual_hit = UUID(manual_check_id_raw) in manual_check_ids
            except ValueError:
                manual_hit = False
        if meta_doc and meta_doc == doc_number_norm:
            relevant_alerts.append(alert)
            continue
        if case_hit or linked_case_hit or manual_hit:
            relevant_alerts.append(alert)
            continue
        if source_origin == "caso" and alert.entity_id in filtered_case_ids:
            relevant_alerts.append(alert)

    review_by_alert_id: dict[UUID, SarlaftAuditLog] = {}
    if relevant_alerts:
        review_rows = (
            db.query(SarlaftAuditLog)
            .filter(
                SarlaftAuditLog.tenant_id == current_user.tenant_id,
                SarlaftAuditLog.action == "internal_alert_reviewed",
                SarlaftAuditLog.entity_type == "internal_alert",
                SarlaftAuditLog.entity_id.in_([a.id for a in relevant_alerts]),
            )
            .order_by(SarlaftAuditLog.created_at.desc())
            .all()
        )
        for rev in review_rows:
            if rev.entity_id and rev.entity_id not in review_by_alert_id:
                review_by_alert_id[rev.entity_id] = rev

    case_map = {c.id: c for c in cases}
    full_names = sorted(
        {
            str(v).strip().upper()
            for v in (
                [p.full_name for p in filtered_parties]
                + [m.full_name for m in manual_checks]
            )
            if str(v or "").strip()
        }
    )

    case_items = []
    for c in cases:
        cliente_party = next((p for p in filtered_parties if p.case_id == c.id and (p.role or "").strip().lower() == "cliente"), None)
        meta = cliente_party.metadata_json if (cliente_party and isinstance(cliente_party.metadata_json, dict)) else {}
        case_items.append(
            SarlaftSubjectCaseItem(
                case_id=c.id,
                operacion_ref=c.operacion_ref,
                status=c.status,
                risk_level=c.risk_level,
                payment_method=c.payment_method,
                transaction_amount_cop=c.transaction_amount_cop,
                cash_amount_cop=c.cash_amount_cop,
                placa=str(meta.get("placa") or "").strip() or None,
                tipo_vehiculo=str(meta.get("tipo_vehiculo") or "").strip() or None,
                created_at=c.created_at,
            )
        )

    manual_items = []
    for m in manual_checks:
        _, source_coverage = _source_coverage_from_hits(m.hits_json)
        manual_items.append(
            SarlaftSubjectManualCheckItem(
                manual_check_id=m.id,
                full_name=m.full_name,
                dataset=m.dataset,
                risk_level=m.risk_level,
                risk_score=m.risk_score,
                hits_count=m.hits_count,
                alert=bool(m.alert),
                source_coverage=source_coverage,
                certificate_code=m.certificate_code,
                certificate_issued_at=m.certificate_issued_at,
                created_at=m.created_at,
            )
        )

    alert_items = []
    for alert in relevant_alerts:
        meta = alert.after_json if isinstance(alert.after_json, dict) else {}
        source_origin = str(meta.get("source_origin") or "").strip().lower() or "caso"
        linked_case_id_raw = str(meta.get("linked_case_id") or "").strip()
        resolved_case_id = alert.entity_id if source_origin == "caso" else None
        if not resolved_case_id and linked_case_id_raw:
            try:
                resolved_case_id = UUID(linked_case_id_raw)
            except ValueError:
                resolved_case_id = None
        case = case_map.get(resolved_case_id) if resolved_case_id else None
        review = review_by_alert_id.get(alert.id)
        review_meta = review.after_json if (review and isinstance(review.after_json, dict)) else {}
        alert_items.append(
            SarlaftSubjectAlertItem(
                alert_id=alert.id,
                source_origin=source_origin,
                alert_level=str(meta.get("alert_level") or "media"),
                operation_classification=str(meta.get("operation_classification") or "").strip() or None,
                rule_code=str(meta.get("rule_code") or "").strip() or None,
                reason=str(meta.get("reason") or "").strip() or None,
                case_id=resolved_case_id,
                operacion_ref=case.operacion_ref if case else None,
                risk_level=case.risk_level if case else None,
                decision_status=str(review_meta.get("decision") or "").strip().lower() or None,
                reviewed_at=review.created_at if review else None,
                created_at=alert.created_at,
            )
        )

    documents: list[SarlaftSubjectDocumentItem] = []
    for m in manual_checks:
        if m.certificate_code or m.certificate_issued_at:
            documents.append(
                SarlaftSubjectDocumentItem(
                    kind="certificado_manual",
                    title=f"Certificado consulta manual ({m.dataset})",
                    created_at=m.certificate_issued_at or m.created_at,
                    reference_id=str(m.id),
                    notes=m.certificate_code,
                )
            )

    if cases:
        case_ids = [c.id for c in cases]
        sirel_reports = (
            db.query(SarlaftSirelReport)
            .filter(
                SarlaftSirelReport.tenant_id == current_user.tenant_id,
                SarlaftSirelReport.case_id.in_(case_ids),
            )
            .order_by(SarlaftSirelReport.created_at.desc())
            .all()
        )
        for rep in sirel_reports:
            c = case_map.get(rep.case_id)
            documents.append(
                SarlaftSubjectDocumentItem(
                    kind="sirel_reporte",
                    title=f"Reporte SIREL ({rep.status})",
                    created_at=rep.sent_at or rep.created_at,
                    reference_id=str(rep.case_id),
                    url=rep.evidence_url,
                    notes=(c.operacion_ref if c else None),
                )
            )

    current_risk_level = None
    if case_items:
        current_risk_level = case_items[0].risk_level
    elif manual_items:
        current_risk_level = manual_items[0].risk_level

    return SarlaftSubjectExpedienteResponse(
        doc_type=doc_type_norm or (parties[0].doc_type if parties else (manual_checks[0].doc_type if manual_checks else None)),
        doc_number=doc_number_norm,
        full_names=full_names,
        current_risk_level=current_risk_level,
        cases=case_items,
        manual_checks=manual_items,
        alerts=alert_items,
        documents=sorted(documents, key=lambda d: d.created_at, reverse=True),
    )


@router.post("/alerts/internal/{alert_id}/decision", response_model=SarlaftInternalAlertResponse)
def decide_sarlaft_internal_alert(
    alert_id: UUID,
    payload: SarlaftInternalAlertDecisionRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para decidir alertas SARLAFT.",
        )

    alert_row = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.id == alert_id,
            SarlaftAuditLog.tenant_id == current_user.tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
        )
        .first()
    )
    if not alert_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alerta interna SARLAFT no encontrada.")

    existing_review = _latest_alert_review(db, current_user.tenant_id, alert_row.id)
    if existing_review:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta DDI ya fue cerrada. No se puede volver a decidir.",
        )

    meta = alert_row.after_json if isinstance(alert_row.after_json, dict) else {}
    source_origin = str(meta.get("source_origin") or "").strip().lower() or "caso"
    linked_case_id_raw = str(meta.get("linked_case_id") or "").strip() or None
    resolved_case_id: UUID | None = None
    if source_origin == "caso":
        resolved_case_id = alert_row.entity_id
    elif linked_case_id_raw:
        try:
            resolved_case_id = UUID(linked_case_id_raw)
        except ValueError:
            resolved_case_id = None
    if not resolved_case_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esta alerta no tiene caso vinculado para diligenciar DDI.",
        )

    case = None
    case = (
        db.query(SarlaftCase)
        .filter(
            SarlaftCase.id == resolved_case_id,
            SarlaftCase.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caso SARLAFT vinculado no encontrado.")

    if payload.decision == "justificada":
        case.status = "inusual_justificada"
    else:
        case.status = "sospechosa_ros_pendiente"
        case.risk_level = "rojo"

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="internal_alert_reviewed",
        entity_type="internal_alert",
        entity_id=alert_row.id,
        after_json={
            "decision": payload.decision,
            "notes": (payload.notes or "").strip() or None,
            "funds_source_declaration": payload.funds_source_declaration.strip(),
            "economic_activity_support": payload.economic_activity_support.strip(),
            "customer_profile": payload.customer_profile.strip(),
            "operation_justification": payload.operation_justification.strip(),
            "relationship_with_assets": payload.relationship_with_assets.strip(),
            "acts_on_behalf": payload.acts_on_behalf,
            "pep_status": payload.pep_status,
            "payment_profile_consistency": payload.payment_profile_consistency,
            "cashier_interview": payload.cashier_interview,
            "unusual_signals": payload.unusual_signals,
            "support_refs": payload.support_refs,
            "official_conclusion": payload.official_conclusion.strip(),
            "follow_up_required": bool(payload.follow_up_required),
            "follow_up_date": payload.follow_up_date.isoformat() if payload.follow_up_date else None,
            "alert_log_id": str(alert_row.id),
            "case_id": str(resolved_case_id),
        },
    )
    db.commit()

    # Respuesta compatible con la bandeja.
    operation_classification = str(meta.get("operation_classification") or "").strip() or None
    if payload.decision == "sospechosa":
        operation_classification = "operacion_sospechosa"
    comparison = _match_context_for_alert(
        db,
        tenant_id=current_user.tenant_id,
        case=case,
        meta=meta,
    )
    return SarlaftInternalAlertResponse(
        id=alert_row.id,
        case_id=resolved_case_id,
        operacion_ref=case.operacion_ref if case else None,
        alert_level=str(meta.get("alert_level") or "media"),
        source_origin=source_origin,
        operation_classification=operation_classification,
        rule_code=str(meta.get("rule_code") or "").strip() or None,
        reason=str(meta.get("reason") or "").strip() or None,
        metrics=meta.get("metrics") if isinstance(meta.get("metrics"), dict) else None,
        risk_level=case.risk_level if case else None,
        payment_method=str(meta.get("payment_method") or "").strip() or (case.payment_method if case else None),
        transaction_amount_cop=Decimal(str(meta.get("transaction_amount_cop"))) if meta.get("transaction_amount_cop") is not None else (case.transaction_amount_cop if case else None),
        cash_amount_cop=Decimal(str(meta.get("cash_amount_cop"))) if meta.get("cash_amount_cop") is not None else (case.cash_amount_cop if case else None),
        decision_status=payload.decision,
        decision_notes=(payload.notes or "").strip() or None,
        reviewed_at=datetime.utcnow(),
        created_at=alert_row.created_at,
        **comparison,
    )


@router.post("/alerts/internal/{alert_id}/create-case", response_model=SarlaftCaseResponse)
def create_case_from_internal_alert(
    alert_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para crear caso desde alerta interna.",
        )
    alert_row = (
        db.query(SarlaftAuditLog)
        .filter(
            SarlaftAuditLog.id == alert_id,
            SarlaftAuditLog.tenant_id == current_user.tenant_id,
            SarlaftAuditLog.action == "internal_alert_generated",
        )
        .first()
    )
    if not alert_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alerta interna no encontrada.")
    meta = alert_row.after_json if isinstance(alert_row.after_json, dict) else {}
    source_origin = str(meta.get("source_origin") or "").strip().lower() or "caso"
    if source_origin == "caso":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La alerta ya corresponde a un caso existente.",
        )
    linked_case_id_raw = str(meta.get("linked_case_id") or "").strip()
    if linked_case_id_raw:
        try:
            linked_case_id = UUID(linked_case_id_raw)
            existing_case = (
                db.query(SarlaftCase)
                .filter(SarlaftCase.id == linked_case_id, SarlaftCase.tenant_id == current_user.tenant_id)
                .first()
            )
            if existing_case:
                parties = (
                    db.query(SarlaftCaseParty)
                    .filter(
                        SarlaftCaseParty.case_id == existing_case.id,
                        SarlaftCaseParty.tenant_id == current_user.tenant_id,
                    )
                    .all()
                )
                return _build_case_response(db, existing_case, parties)
        except ValueError:
            pass

    # Resolver fuente y crear parte cliente básica.
    full_name = "Cliente no identificado"
    doc_number = None
    doc_type = "CC"
    if source_origin == "manual":
        manual_check_id_raw = str(meta.get("manual_check_id") or "").strip()
        if manual_check_id_raw:
            try:
                manual_row = (
                    db.query(SarlaftManualCheck)
                    .filter(
                        SarlaftManualCheck.id == UUID(manual_check_id_raw),
                        SarlaftManualCheck.tenant_id == current_user.tenant_id,
                    )
                    .first()
                )
                if manual_row:
                    full_name = manual_row.full_name or full_name
                    doc_number = manual_row.doc_number
                    doc_type = manual_row.doc_type or doc_type
            except ValueError:
                pass
    elif source_origin == "lote":
        batch_row_id_raw = str(meta.get("batch_row_id") or "").strip()
        if batch_row_id_raw:
            try:
                batch_row = (
                    db.query(SarlaftBatchRow)
                    .filter(
                        SarlaftBatchRow.id == UUID(batch_row_id_raw),
                        SarlaftBatchRow.tenant_id == current_user.tenant_id,
                    )
                    .first()
                )
                if batch_row:
                    full_name = batch_row.full_name or full_name
                    doc_number = batch_row.doc_number
                    doc_type = batch_row.doc_type or doc_type
            except ValueError:
                pass

    normalized_doc = (doc_number or "").strip()
    if not normalized_doc:
        normalized_doc = f"AUTO-{str(alert_id)[:8].upper()}"
        doc_type = "OTRO"

    case = SarlaftCase(
        tenant_id=current_user.tenant_id,
        sede_id=None,
        operacion_ref=f"ALT-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{str(alert_id)[:8].upper()}",
        status="in_review",
        risk_level="rojo" if str(meta.get("risk_level") or "").strip().lower() == "rojo" else "amarillo",
        risk_score=Decimal(str(meta.get("risk_score") or "0")),
        transaction_amount_cop=Decimal("0"),
        cash_amount_cop=Decimal("0"),
        payment_method="otro",
        created_by_user_id=current_user.id,
    )
    db.add(case)
    db.flush()
    party = SarlaftCaseParty(
        case_id=case.id,
        tenant_id=current_user.tenant_id,
        role="cliente",
        doc_type=(doc_type or "CC").strip()[:20],
        doc_number=normalized_doc[:40],
        full_name=(full_name or "Cliente no identificado").strip()[:220],
        metadata_json={"origen_alerta": source_origin, "internal_alert_id": str(alert_id)},
    )
    db.add(party)

    updated_meta = dict(meta)
    updated_meta["linked_case_id"] = str(case.id)
    alert_row.after_json = updated_meta
    alert_row.entity_type = "alert_linked_case"

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="case_created_from_internal_alert",
        entity_type="case",
        entity_id=case.id,
        after_json={
            "source_origin": source_origin,
            "internal_alert_id": str(alert_id),
        },
    )
    db.commit()
    db.refresh(case)
    parties = (
        db.query(SarlaftCaseParty)
        .filter(SarlaftCaseParty.case_id == case.id, SarlaftCaseParty.tenant_id == current_user.tenant_id)
        .all()
    )
    return _build_case_response(db, case, parties)


@router.post("/cases", response_model=SarlaftCaseResponse, status_code=status.HTTP_201_CREATED)
def create_sarlaft_case(
    payload: SarlaftCaseCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para crear casos SARLAFT.",
        )

    if payload.sede_id:
        assert_sucursal_in_tenant(db, payload.sede_id, current_user.tenant_id)

    operacion_ref = (payload.operacion_ref or "").strip()
    if not operacion_ref:
        operacion_ref = f"MAN-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{str(uuid4())[:8].upper()}"

    case = SarlaftCase(
        tenant_id=current_user.tenant_id,
        sede_id=payload.sede_id,
        operacion_ref=operacion_ref,
        status="open",
        risk_level="verde",
        risk_score=Decimal("0"),
        transaction_amount_cop=payload.transaction_amount_cop,
        cash_amount_cop=payload.cash_amount_cop,
        payment_method=payload.payment_method,
        created_by_user_id=current_user.id,
    )
    db.add(case)
    db.flush()

    parties_out: list[SarlaftCaseParty] = []
    for party in payload.parties:
        row = SarlaftCaseParty(
            case_id=case.id,
            tenant_id=current_user.tenant_id,
            role=party.role,
            doc_type=party.doc_type.strip(),
            doc_number=party.doc_number.strip(),
            full_name=party.full_name.strip(),
            phone=(party.phone or "").strip() or None,
            email=(party.email or "").strip().lower() or None,
            city=(party.city or "").strip() or None,
            address=(party.address or "").strip() or None,
            metadata_json=party.metadata_json,
        )
        db.add(row)
        parties_out.append(row)

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="case_created",
        entity_type="case",
        entity_id=case.id,
        after_json={
            "operacion_ref": case.operacion_ref,
            "status": case.status,
            "risk_level": case.risk_level,
            "risk_score": str(case.risk_score),
            "payment_method": case.payment_method,
            "transaction_amount_cop": str(case.transaction_amount_cop),
            "cash_amount_cop": str(case.cash_amount_cop),
            "parties_count": len(parties_out),
        },
    )
    db.commit()
    db.refresh(case)

    saved_parties = (
        db.query(SarlaftCaseParty)
        .filter(SarlaftCaseParty.case_id == case.id, SarlaftCaseParty.tenant_id == current_user.tenant_id)
        .all()
    )
    return _build_case_response(db, case, saved_parties)


@router.get("/cases/{case_id}", response_model=SarlaftCaseResponse)
def get_sarlaft_case(
    case_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para consultar casos SARLAFT.",
        )

    case = (
        db.query(SarlaftCase)
        .filter(SarlaftCase.id == case_id, SarlaftCase.tenant_id == current_user.tenant_id)
        .first()
    )
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caso SARLAFT no encontrado.")

    parties = (
        db.query(SarlaftCaseParty)
        .filter(SarlaftCaseParty.case_id == case.id, SarlaftCaseParty.tenant_id == current_user.tenant_id)
        .all()
    )
    return _build_case_response(db, case, parties)


@router.get("/sirel/queue", response_model=list[SarlaftSirelQueueItem])
def list_sarlaft_sirel_queue(
    status_filter: str = Query(default="pending", alias="status"),
    sede_id: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para listar bandeja SIREL.",
        )

    rows_q = (
        db.query(SarlaftCase)
        .filter(
            SarlaftCase.tenant_id == current_user.tenant_id,
            SarlaftCase.status.in_(["sospechosa_ros_pendiente", "sospechosa_ros_reportada"]),
        )
        .order_by(SarlaftCase.created_at.desc())
    )
    if sede_id:
        assert_sucursal_in_tenant(db, sede_id, current_user.tenant_id)
        rows_q = rows_q.filter(SarlaftCase.sede_id == sede_id)
    rows = rows_q.limit(limit).all()
    if not rows:
        return []

    case_ids = [c.id for c in rows]
    parties = (
        db.query(SarlaftCaseParty)
        .filter(
            SarlaftCaseParty.tenant_id == current_user.tenant_id,
            SarlaftCaseParty.case_id.in_(case_ids),
            SarlaftCaseParty.role == "cliente",
        )
        .all()
    )
    party_by_case_id: dict[UUID, SarlaftCaseParty] = {p.case_id: p for p in parties}
    reports = (
        db.query(SarlaftSirelReport)
        .filter(
            SarlaftSirelReport.tenant_id == current_user.tenant_id,
            SarlaftSirelReport.case_id.in_(case_ids),
        )
        .all()
    )
    report_by_case_id: dict[UUID, SarlaftSirelReport] = {r.case_id: r for r in reports}
    alerts_by_case_id = _latest_alerts_map_for_cases(db, current_user.tenant_id, case_ids)
    alert_ids = [a.id for a in alerts_by_case_id.values() if a and a.id]
    reviews_by_alert_id = _latest_reviews_map_for_alerts(db, current_user.tenant_id, alert_ids)
    sender_user_ids = [r.sent_by_user_id for r in reports if r.sent_by_user_id]
    senders: dict[UUID, str] = {}
    if sender_user_ids:
        sender_rows = (
            db.query(Usuario)
            .filter(
                Usuario.tenant_id == current_user.tenant_id,
                Usuario.id.in_(sender_user_ids),
            )
            .all()
        )
        senders = {
            s.id: (s.nombre_completo or s.email or str(s.id))
            for s in sender_rows
        }

    out: list[SarlaftSirelQueueItem] = []
    for case in rows:
        report = report_by_case_id.get(case.id)
        sirel_status = "reportado" if report and report.status == "reportado" else "pendiente_envio"
        norm_filter = (status_filter or "pending").strip().lower()
        if norm_filter in {"pending", "pendiente"} and sirel_status != "pendiente_envio":
            continue
        if norm_filter in {"reported", "reportado"} and sirel_status != "reportado":
            continue
        cliente = party_by_case_id.get(case.id)
        alert_row = alerts_by_case_id.get(case.id)
        review_row = reviews_by_alert_id.get(alert_row.id) if alert_row else None
        alert_meta = alert_row.after_json if (alert_row and isinstance(alert_row.after_json, dict)) else {}
        review_meta = review_row.after_json if (review_row and isinstance(review_row.after_json, dict)) else {}
        pre_ros_text = (report.pre_ros_text or "").strip() if report else ""
        if not pre_ros_text:
            pre_ros_text = _build_pre_ros_text(
                case=case,
                cliente=cliente,
                alert_row=alert_row,
                review_row=review_row,
            )
        meta = cliente.metadata_json if (cliente and isinstance(cliente.metadata_json, dict)) else {}
        out.append(
            SarlaftSirelQueueItem(
                case_id=case.id,
                operacion_ref=case.operacion_ref,
                status=case.status,
                risk_level=case.risk_level,
                payment_method=case.payment_method,
                transaction_amount_cop=case.transaction_amount_cop,
                cash_amount_cop=case.cash_amount_cop,
                placa=str(meta.get("placa") or "").strip() or None,
                tipo_vehiculo=str(meta.get("tipo_vehiculo") or "").strip() or None,
                cliente_doc_type=cliente.doc_type if cliente else None,
                cliente_doc_number=cliente.doc_number if cliente else None,
                cliente_full_name=cliente.full_name if cliente else None,
                operation_classification=str(alert_meta.get("operation_classification") or "").strip() or None,
                alert_reason=str(alert_meta.get("reason") or "").strip() or None,
                decision_status=str(review_meta.get("decision") or "").strip() or None,
                pre_ros_text=pre_ros_text,
                sirel_status=sirel_status,
                sirel_reference=(report.sirel_reference if report else None),
                sirel_sent_at=(report.sent_at if report else None),
                sirel_sent_by_user_id=(report.sent_by_user_id if report else None),
                sirel_sent_by_name=(senders.get(report.sent_by_user_id) if (report and report.sent_by_user_id) else None),
                sirel_notes=(report.notes if report else None),
                evidence_url=(report.evidence_url if report else None),
                created_at=case.created_at,
            )
        )
    return out


@router.post("/sirel/queue/{case_id}/mark-reported", response_model=SarlaftSirelQueueItem)
def mark_sarlaft_sirel_reported(
    case_id: UUID,
    payload: SarlaftSirelMarkReportedRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para marcar reporte SIREL.",
        )

    case = (
        db.query(SarlaftCase)
        .filter(SarlaftCase.id == case_id, SarlaftCase.tenant_id == current_user.tenant_id)
        .first()
    )
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caso SARLAFT no encontrado.")
    if case.status not in {"sospechosa_ros_pendiente", "sospechosa_ros_reportada"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo casos en flujo de revisión SARLAFT pueden registrarse en SIREL.",
        )

    report = (
        db.query(SarlaftSirelReport)
        .filter(
            SarlaftSirelReport.tenant_id == current_user.tenant_id,
            SarlaftSirelReport.case_id == case.id,
        )
        .first()
    )
    alert_row = _latest_alert_for_case(db, current_user.tenant_id, case.id)
    review_row = _latest_alert_review(db, current_user.tenant_id, alert_row.id if alert_row else None)
    cliente = (
        db.query(SarlaftCaseParty)
        .filter(
            SarlaftCaseParty.tenant_id == current_user.tenant_id,
            SarlaftCaseParty.case_id == case.id,
            SarlaftCaseParty.role == "cliente",
        )
        .first()
    )
    pre_ros_text = _build_pre_ros_text(
        case=case,
        cliente=cliente,
        alert_row=alert_row,
        review_row=review_row,
    )
    if report is None:
        report = SarlaftSirelReport(
            tenant_id=current_user.tenant_id,
            case_id=case.id,
            status="reportado",
            report_type="ros",
            sirel_reference=payload.sirel_reference.strip(),
            sent_at=payload.sent_at or datetime.utcnow(),
            sent_by_user_id=current_user.id,
            pre_ros_text=pre_ros_text,
            notes=(payload.notes or "").strip() or None,
            evidence_url=payload.evidence_url.strip(),
        )
        db.add(report)
    else:
        before = {
            "status": report.status,
            "sirel_reference": report.sirel_reference,
            "sent_at": report.sent_at.isoformat() if report.sent_at else None,
            "notes": report.notes,
            "evidence_url": report.evidence_url,
        }
        report.status = "reportado"
        report.sirel_reference = payload.sirel_reference.strip()
        report.sent_at = payload.sent_at or datetime.utcnow()
        report.sent_by_user_id = current_user.id
        report.pre_ros_text = pre_ros_text
        report.notes = (payload.notes or "").strip() or None
        report.evidence_url = payload.evidence_url.strip()
        log_sarlaft_event(
            db,
            tenant_id=current_user.tenant_id,
            actor_user=current_user,
            action="sirel_report_updated",
            entity_type="sirel_report",
            entity_id=report.id,
            before_json=before,
            after_json={
                "status": report.status,
                "sirel_reference": report.sirel_reference,
                "sent_at": report.sent_at.isoformat() if report.sent_at else None,
                "notes": report.notes,
                "evidence_url": report.evidence_url,
                "case_id": str(case.id),
            },
        )

    if case.status == "sospechosa_ros_pendiente":
        case.status = "sospechosa_ros_reportada"

    log_sarlaft_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user=current_user,
        action="sirel_report_marked",
        entity_type="case",
        entity_id=case.id,
        after_json={
            "case_status": case.status,
            "sirel_reference": payload.sirel_reference.strip(),
            "sent_at": (payload.sent_at or datetime.utcnow()).isoformat(),
            "report_type": "ros",
        },
    )
    db.commit()
    db.refresh(report)
    db.refresh(case)

    meta = cliente.metadata_json if (cliente and isinstance(cliente.metadata_json, dict)) else {}
    alert_meta = alert_row.after_json if (alert_row and isinstance(alert_row.after_json, dict)) else {}
    review_meta = review_row.after_json if (review_row and isinstance(review_row.after_json, dict)) else {}
    return SarlaftSirelQueueItem(
        case_id=case.id,
        operacion_ref=case.operacion_ref,
        status=case.status,
        risk_level=case.risk_level,
        payment_method=case.payment_method,
        transaction_amount_cop=case.transaction_amount_cop,
        cash_amount_cop=case.cash_amount_cop,
        placa=str(meta.get("placa") or "").strip() or None,
        tipo_vehiculo=str(meta.get("tipo_vehiculo") or "").strip() or None,
        cliente_doc_type=cliente.doc_type if cliente else None,
        cliente_doc_number=cliente.doc_number if cliente else None,
        cliente_full_name=cliente.full_name if cliente else None,
        operation_classification=str(alert_meta.get("operation_classification") or "").strip() or None,
        alert_reason=str(alert_meta.get("reason") or "").strip() or None,
        decision_status=str(review_meta.get("decision") or "").strip() or None,
        pre_ros_text=(report.pre_ros_text or "").strip(),
        sirel_status="reportado",
        sirel_reference=report.sirel_reference,
        sirel_sent_at=report.sent_at,
        sirel_sent_by_user_id=report.sent_by_user_id,
        sirel_sent_by_name=current_user.nombre_completo or current_user.email,
        sirel_notes=report.notes,
        evidence_url=report.evidence_url,
        created_at=case.created_at,
    )


@router.get("/sirel/queue/{case_id}/pre-ros.txt")
def download_sarlaft_pre_ros_txt(
    case_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para descargar pre-ROS.",
        )
    case = (
        db.query(SarlaftCase)
        .filter(SarlaftCase.id == case_id, SarlaftCase.tenant_id == current_user.tenant_id)
        .first()
    )
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caso SARLAFT no encontrado.")
    if case.status not in {"sospechosa_ros_pendiente", "sospechosa_ros_reportada"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El pre-ROS aplica para casos sospechosos en flujo ROS.",
        )
    cliente = (
        db.query(SarlaftCaseParty)
        .filter(
            SarlaftCaseParty.tenant_id == current_user.tenant_id,
            SarlaftCaseParty.case_id == case.id,
            SarlaftCaseParty.role == "cliente",
        )
        .first()
    )
    alert_row = _latest_alert_for_case(db, current_user.tenant_id, case.id)
    review_row = _latest_alert_review(db, current_user.tenant_id, alert_row.id if alert_row else None)
    text_content = _build_pre_ros_text(
        case=case,
        cliente=cliente,
        alert_row=alert_row,
        review_row=review_row,
    )
    filename = f"pre_ros_{case.operacion_ref.replace(' ', '_')}.txt"
    return Response(
        content=text_content.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sirel/queue/{case_id}/expediente-template.txt")
def download_sarlaft_expediente_template_txt(
    case_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para descargar plantilla de expediente.",
        )
    case = (
        db.query(SarlaftCase)
        .filter(SarlaftCase.id == case_id, SarlaftCase.tenant_id == current_user.tenant_id)
        .first()
    )
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caso SARLAFT no encontrado.")
    if case.status not in {"sospechosa_ros_pendiente", "sospechosa_ros_reportada"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La plantilla aplica para casos sospechosos en flujo ROS.",
        )
    cliente = (
        db.query(SarlaftCaseParty)
        .filter(
            SarlaftCaseParty.tenant_id == current_user.tenant_id,
            SarlaftCaseParty.case_id == case.id,
            SarlaftCaseParty.role == "cliente",
        )
        .first()
    )
    alert_row = _latest_alert_for_case(db, current_user.tenant_id, case.id)
    review_row = _latest_alert_review(db, current_user.tenant_id, alert_row.id if alert_row else None)
    alert_meta = alert_row.after_json if (alert_row and isinstance(alert_row.after_json, dict)) else {}
    review_meta = review_row.after_json if (review_row and isinstance(review_row.after_json, dict)) else {}
    template_content = "\n".join(
        [
            "PLANTILLA EXPEDIENTE ROS - SARLAFT",
            "",
            "=== 01_IDENTIFICACION_CASO ===",
            f"ID caso: {case.id}",
            f"Referencia operacion: {case.operacion_ref}",
            f"Estado caso: {case.status}",
            f"Nivel riesgo: {case.risk_level}",
            f"Score riesgo: {float(case.risk_score or 0):.2f}",
            f"Fecha creacion caso: {case.created_at.strftime('%Y-%m-%d %H:%M:%S') if case.created_at else 'N/D'}",
            f"Monto operacion COP: {float(case.transaction_amount_cop or 0):,.2f}",
            f"Monto efectivo COP: {float(case.cash_amount_cop or 0):,.2f}",
            f"Metodo pago: {case.payment_method}",
            f"Cliente: {cliente.full_name if cliente else 'N/D'}",
            f"Documento cliente: {((cliente.doc_type or '') + ' ' + (cliente.doc_number or '')).strip() if cliente else 'N/D'}",
            "",
            "=== 02_MOTIVO_SOSPECHA ===",
            f"Clasificacion operacion: {str(alert_meta.get('operation_classification') or '').strip() or 'N/D'}",
            f"Regla interna: {str(alert_meta.get('rule_code') or '').strip() or 'N/D'}",
            f"Motivo alerta: {str(alert_meta.get('reason') or '').strip() or 'N/D'}",
            "Narrativa oficial (completar): ______________________________________________",
            "",
            "=== 03_DDI ===",
            f"Origen fondos declarado: {str(review_meta.get('funds_source_declaration') or '').strip() or 'N/D'}",
            f"Soporte actividad economica: {str(review_meta.get('economic_activity_support') or '').strip() or 'N/D'}",
            f"Entrevista cajero: {str(review_meta.get('cashier_interview') or '').strip() or 'N/D'}",
            f"Referencias soporte: {', '.join(review_meta.get('support_refs') or []) if isinstance(review_meta.get('support_refs'), list) else 'N/D'}",
            f"Notas oficial: {str(review_meta.get('notes') or '').strip() or 'N/D'}",
            "",
            "=== 04_REPORTE_SIREL ===",
            "Radicado SIREL: ______________________________________________",
            "Fecha/hora envio: ____________________________________________",
            "URL evidencia cargue: ________________________________________",
            "Usuario responsable: _________________________________________",
            "",
            "=== 05_CHECKLIST_CIERRE ===",
            "[ ] DDI completa y coherente",
            "[ ] Soportes anexos cargados",
            "[ ] Pre-ROS adjunto",
            "[ ] ROS radicado en SIREL",
            "[ ] Evidencia de cargue archivada",
            "[ ] Acta de cierre interno firmada",
            "",
            "=== ESTRUCTURA CARPETA RECOMENDADA ===",
            "01_identificacion_caso.pdf",
            "02_ddi_formulario.pdf",
            "03_soportes_cliente/",
            "04_pre_ros.txt",
            "05_ros_sirel_constancia.pdf",
            "06_acta_cierre_interno.pdf",
        ]
    )
    filename = f"expediente_ros_template_{case.operacion_ref.replace(' ', '_')}.txt"
    return Response(
        content=template_content.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sirel/queue/{case_id}/expediente-template.pdf")
def download_sarlaft_expediente_template_pdf(
    case_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    if current_user.rol not in {RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.OFICIAL_CUMPLIMIENTO}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para descargar plantilla de expediente.",
        )
    case = (
        db.query(SarlaftCase)
        .filter(SarlaftCase.id == case_id, SarlaftCase.tenant_id == current_user.tenant_id)
        .first()
    )
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caso SARLAFT no encontrado.")
    if case.status not in {"sospechosa_ros_pendiente", "sospechosa_ros_reportada"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La plantilla aplica para casos sospechosos en flujo ROS.",
        )
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    cliente = (
        db.query(SarlaftCaseParty)
        .filter(
            SarlaftCaseParty.tenant_id == current_user.tenant_id,
            SarlaftCaseParty.case_id == case.id,
            SarlaftCaseParty.role == "cliente",
        )
        .first()
    )
    alert_row = _latest_alert_for_case(db, current_user.tenant_id, case.id)
    review_row = _latest_alert_review(db, current_user.tenant_id, alert_row.id if alert_row else None)
    alert_meta = alert_row.after_json if (alert_row and isinstance(alert_row.after_json, dict)) else {}
    review_meta = review_row.after_json if (review_row and isinstance(review_row.after_json, dict)) else {}
    pre_ros_text = _build_pre_ros_text(
        case=case,
        cliente=cliente,
        alert_row=alert_row,
        review_row=review_row,
    )
    pdf_buffer = build_sarlaft_expediente_template_pdf(
        tenant_nombre=(tenant.nombre_comercial or tenant.nombre) if tenant else "CDASOFT",
        tenant_nit=(tenant.nit_cda if tenant else None),
        tenant_logo_url=(tenant.logo_url if tenant else None),
        case_id=str(case.id),
        operacion_ref=case.operacion_ref,
        case_status=case.status,
        risk_level=case.risk_level,
        risk_score=float(case.risk_score or 0),
        created_at=case.created_at,
        transaction_amount_cop=float(case.transaction_amount_cop or 0),
        cash_amount_cop=float(case.cash_amount_cop or 0),
        payment_method=case.payment_method,
        cliente_nombre=(cliente.full_name if cliente else None),
        cliente_documento=(
            f"{(cliente.doc_type or '').strip()} {(cliente.doc_number or '').strip()}".strip() if cliente else None
        ),
        operation_classification=str(alert_meta.get("operation_classification") or "").strip() or None,
        rule_code=str(alert_meta.get("rule_code") or "").strip() or None,
        alert_reason=str(alert_meta.get("reason") or "").strip() or None,
        funds_source_declaration=str(review_meta.get("funds_source_declaration") or "").strip() or None,
        economic_activity_support=str(review_meta.get("economic_activity_support") or "").strip() or None,
        cashier_interview=str(review_meta.get("cashier_interview") or "").strip() or None,
        support_refs=[str(x).strip() for x in (review_meta.get("support_refs") or []) if str(x).strip()]
        if isinstance(review_meta.get("support_refs"), list)
        else [],
        official_notes=str(review_meta.get("notes") or "").strip() or None,
        pre_ros_text=pre_ros_text,
        generated_by=current_user.nombre_completo or current_user.email,
        generated_at=datetime.utcnow(),
    )
    filename = f"expediente_ros_template_{case.operacion_ref.replace(' ', '_')}.pdf"
    return Response(
        content=pdf_buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
