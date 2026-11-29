"""Procesamiento asíncrono de listas nacionales SARLAFT (no bloquea Caja)."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.integrations.coresoft_http import CoreSoftError, coresoft_enabled
from app.integrations.coresoft_sarlaft import consultar_listas_nacionales
from app.models.sarlaft_case import SarlaftCase
from app.models.sarlaft_case_party import SarlaftCaseParty
from app.models.sarlaft_manual_check import SarlaftManualCheck
from app.models.sarlaft_national_job import SarlaftNationalJob
from app.services.sarlaft_audit import log_sarlaft_event
from app.services.sarlaft_hits import (
    build_stored_hits,
    identity_from_hits,
    national_hit_count,
    opensanctions_results_from_hits,
    risk_from_national_sources,
    upgrade_risk_level,
    usable_doc_number,
)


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
    doc = usable_doc_number(doc_number)
    if not doc:
        return None
    existing = (
        db.query(SarlaftNationalJob)
        .filter(
            SarlaftNationalJob.tenant_id == tenant_id,
            SarlaftNationalJob.source_case_id == source_case_id,
            SarlaftNationalJob.doc_number == doc,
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


def process_due_national_jobs(db: Session, *, limit: int = 100, tenant_id: UUID | None = None) -> int:
    now = datetime.utcnow()
    q = db.query(SarlaftNationalJob).filter(
        SarlaftNationalJob.status.in_(["queued", "retry"]),
        SarlaftNationalJob.next_run_at <= now,
    )
    if tenant_id:
        q = q.filter(SarlaftNationalJob.tenant_id == tenant_id)
    jobs = (
        q.order_by(SarlaftNationalJob.next_run_at.asc(), SarlaftNationalJob.created_at.asc())
        .limit(max(1, int(limit)))
        .all()
    )
    processed = 0
    for job in jobs:
        processed += 1
        _process_one_national_job(db, job)
    return processed


def process_national_jobs_for_case(db: Session, *, tenant_id: UUID, source_case_id: UUID) -> int:
    jobs = (
        db.query(SarlaftNationalJob)
        .filter(
            SarlaftNationalJob.tenant_id == tenant_id,
            SarlaftNationalJob.source_case_id == source_case_id,
            SarlaftNationalJob.status.in_(["queued", "retry"]),
        )
        .order_by(SarlaftNationalJob.next_run_at.asc())
        .all()
    )
    for job in jobs:
        _process_one_national_job(db, job)
    return len(jobs)


def _process_one_national_job(db: Session, job: SarlaftNationalJob) -> None:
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
            return
        if not coresoft_enabled():
            job.status = "skipped"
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
            return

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

        manual = (
            db.query(SarlaftManualCheck)
            .filter(
                SarlaftManualCheck.tenant_id == job.tenant_id,
                SarlaftManualCheck.source_case_id == case.id,
            )
            .order_by(SarlaftManualCheck.created_at.desc())
            .first()
        )
        if not manual and getattr(case, "linked_manual_check_id", None):
            manual = (
                db.query(SarlaftManualCheck)
                .filter(
                    SarlaftManualCheck.id == case.linked_manual_check_id,
                    SarlaftManualCheck.tenant_id == job.tenant_id,
                )
                .first()
            )
        cliente_docs = {
            (p.doc_number or "").strip()
            for p in db.query(SarlaftCaseParty)
            .filter(
                SarlaftCaseParty.tenant_id == job.tenant_id,
                SarlaftCaseParty.case_id == case.id,
                SarlaftCaseParty.role == "cliente",
            )
            .all()
            if (p.doc_number or "").strip()
        }
        is_pagador_job = bool(cliente_docs) and job.doc_number not in cliente_docs
        if manual:
            if is_pagador_job and isinstance(manual.hits_json, dict):
                stored = dict(manual.hits_json)
                others = stored.get("national_pagador")
                if not isinstance(others, dict):
                    others = {}
                others[str(job.doc_number)] = sources
                stored["national_pagador"] = others
                os_n = len(opensanctions_results_from_hits(stored))
                pagador_hits = sum(
                    national_hit_count(row) for row in others.values() if isinstance(row, dict)
                )
                cliente_hits = national_hit_count(stored.get("national") if isinstance(stored.get("national"), dict) else {})
                manual.hits_json = stored
                manual.hits_count = os_n + cliente_hits + pagador_hits
            else:
                stored = build_stored_hits(
                    opensanctions=opensanctions_results_from_hits(manual.hits_json),
                    national=sources,
                    identity=identity_from_hits(manual.hits_json),
                )
                os_n = len(opensanctions_results_from_hits(stored))
                extra_pagador = 0
                if isinstance(manual.hits_json, dict):
                    others = manual.hits_json.get("national_pagador")
                    if isinstance(others, dict):
                        stored["national_pagador"] = others
                        extra_pagador = sum(
                            national_hit_count(row) for row in others.values() if isinstance(row, dict)
                        )
                manual.hits_json = stored
                manual.hits_count = os_n + hits + extra_pagador
            manual.risk_level = case.risk_level
            manual.alert = case.risk_level in {"amarillo", "rojo"}
            if not case.linked_manual_check_id:
                case.linked_manual_check_id = manual.id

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
                    "source_origin": "caso",
                    "alert_level": "critica",
                    "operation_classification": "operacion_inusual",
                    "rule_code": "NATIONAL_LIST_HIT",
                    "reason": "coincidencia_listas_nacionales",
                    "message": "Coincidencia en listas nacionales (Policía, Procuraduría o Contraloría).",
                    "sources": sources,
                    "cliente_doc_number": job.doc_number,
                    "generated_async": True,
                    "linked_case_id": str(case.id),
                    "manual_check_id": str(manual.id) if manual else None,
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


def _mark_job_failure(job: SarlaftNationalJob, error: str) -> None:
    if int(job.attempts or 0) >= 3:
        job.status = "failed"
        job.finished_at = datetime.utcnow()
    else:
        job.status = "retry"
        backoff_minutes = 5 * int(job.attempts or 1)
        job.next_run_at = datetime.utcnow() + timedelta(minutes=backoff_minutes)
    job.last_error = (error or "")[:2000]
