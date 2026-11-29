"""Procesamiento asíncrono de listas nacionales SARLAFT (no bloquea Caja)."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.integrations.coresoft_http import CoreSoftError, coresoft_enabled
from app.integrations.coresoft_sarlaft import consultar_listas_nacionales
from app.models.sarlaft_case import SarlaftCase
from app.models.sarlaft_national_job import SarlaftNationalJob
from app.services.sarlaft_audit import log_sarlaft_event
from app.services.sarlaft_hits import national_hit_count, risk_from_national_sources, upgrade_risk_level


def enqueue_national_screening_job(
    db: Session,
    *,
    tenant_id: UUID,
    source_case_id: UUID,
    doc_number: str,
    doc_type: str | None = None,
    full_name: str | None = None,
    subject_type: str = "natural",
) -> SarlaftNationalJob | None:
    doc = (doc_number or "").strip()
    if not doc:
        return None
    existing = (
        db.query(SarlaftNationalJob)
        .filter(
            SarlaftNationalJob.tenant_id == tenant_id,
            SarlaftNationalJob.source_case_id == source_case_id,
            SarlaftNationalJob.status.in_(["queued", "retry", "processing"]),
        )
        .first()
    )
    if existing:
        return existing
    row = SarlaftNationalJob(
        tenant_id=tenant_id,
        source_case_id=source_case_id,
        doc_type=(doc_type or "").strip().upper() or None,
        doc_number=doc,
        full_name=(full_name or "").strip() or None,
        subject_type=(subject_type or "natural").strip().lower() or "natural",
        status="queued",
        attempts=0,
        next_run_at=datetime.utcnow(),
    )
    db.add(row)
    return row


def process_due_national_jobs(db: Session, *, limit: int = 100) -> int:
    now = datetime.utcnow()
    jobs = (
        db.query(SarlaftNationalJob)
        .filter(
            SarlaftNationalJob.status.in_(["queued", "retry"]),
            SarlaftNationalJob.next_run_at <= now,
        )
        .order_by(SarlaftNationalJob.next_run_at.asc(), SarlaftNationalJob.created_at.asc())
        .limit(max(1, int(limit)))
        .all()
    )
    processed = 0
    for job in jobs:
        processed += 1
        job.status = "processing"
        job.started_at = datetime.utcnow()
        job.attempts = int(job.attempts or 0) + 1
        db.flush()
        try:
            case = (
                db.query(SarlaftCase)
                .filter(
                    SarlaftCase.id == job.source_case_id,
                    SarlaftCase.tenant_id == job.tenant_id,
                )
                .first()
            )
            if not case:
                job.status = "discarded"
                job.finished_at = datetime.utcnow()
                job.last_error = "case_not_found"
                db.flush()
                continue
            if not coresoft_enabled():
                job.status = "completed"
                job.finished_at = datetime.utcnow()
                job.last_error = "coresoft_disabled"
                log_sarlaft_event(
                    db,
                    tenant_id=job.tenant_id,
                    actor_user=None,
                    action="national_screening_skipped_coresoft_disabled",
                    entity_type="national_job",
                    entity_id=job.id,
                    after_json={"source_case_id": str(case.id)},
                )
                db.flush()
                continue

            report = consultar_listas_nacionales(
                job.doc_number,
                doc_type=job.doc_type,
                subject_type=job.subject_type or "natural",
            )
            sources = report.get("sources") if isinstance(report.get("sources"), dict) else {}
            any_hit = bool(report.get("any_hit"))
            hits = national_hit_count(sources)
            incoming = risk_from_national_sources(sources)
            case.risk_level = upgrade_risk_level(case.risk_level, incoming)
            if incoming == "rojo":
                case.risk_score = max(Decimal(str(case.risk_score or 0)), Decimal("100"))
                case.status = "in_review"

            log_sarlaft_event(
                db,
                tenant_id=job.tenant_id,
                actor_user=None,
                action="national_screening_completed",
                entity_type="case",
                entity_id=case.id,
                after_json={
                    "any_hit": any_hit,
                    "hits_count": hits,
                    "colombia_coverage": bool(report.get("colombia_coverage")),
                    "sources": {
                        key: {
                            "status": row.get("status"),
                            "hit": bool(row.get("hit")),
                            "mensaje": row.get("mensaje"),
                        }
                        for key, row in sources.items()
                        if isinstance(row, dict)
                    },
                    "generated_async": True,
                },
            )
            if any_hit:
                log_sarlaft_event(
                    db,
                    tenant_id=job.tenant_id,
                    actor_user=None,
                    action="internal_alert_generated",
                    entity_type="alert",
                    entity_id=case.id,
                    after_json={
                        "alert_level": "critica",
                        "operation_classification": "operacion_inusual",
                        "rule_code": "NATIONAL_LIST_HIT",
                        "reason": "coincidencia_listas_nacionales",
                        "message": "Coincidencia en listas nacionales (Policía, Procuraduría o Contraloría).",
                        "sources": sources,
                        "cliente_doc_number": job.doc_number,
                        "generated_async": True,
                    },
                )
            job.status = "completed"
            job.finished_at = datetime.utcnow()
            job.last_error = None
            db.flush()
        except CoreSoftError as exc:
            _mark_job_failure(job, str(exc))
            db.flush()
        except Exception as exc:
            _mark_job_failure(job, str(exc))
            db.flush()
    return processed


def _mark_job_failure(job: SarlaftNationalJob, error: str) -> None:
    if int(job.attempts or 0) >= 3:
        job.status = "failed"
        job.finished_at = datetime.utcnow()
    else:
        job.status = "retry"
        backoff_minutes = 5 * int(job.attempts or 1)
        job.next_run_at = datetime.utcnow() + timedelta(minutes=backoff_minutes)
    job.last_error = (error or "")[:2000]
