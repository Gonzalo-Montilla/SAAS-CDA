from __future__ import annotations

from calendar import monthrange
from collections import defaultdict, deque
from datetime import date
from decimal import Decimal
import re
import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_active_sucursal_id, get_admin, get_db, require_nomina_enabled_for_tenant
from app.integrations.coresoft_http import CoreSoftError, coresoft_enabled
from app.integrations.coresoft_sarlaft import consultar_cedula
from app.models.payroll import PayrollEmployee, PayrollProvision, PayrollRun, PayrollSlip
from app.models.tenant import Tenant
from app.models.usuario import Usuario
from app.schemas.payroll import (
    PayrollAdjustIn,
    PayrollCedulaLookupOut,
    PayrollEmployeeIn,
    PayrollEmployeeOut,
    PayrollModeIn,
    PayrollPayIn,
    PayrollRunOut,
    PayrollSlipOut,
    PayrollSlipPatch,
)
from app.integrations.emision_payroll import (
    EmisionError,
    emision_ready,
    extract_cunes,
    extract_generation,
    extract_id,
    extract_status_message,
    get_payroll,
    is_accepted,
    is_rejected,
    post_payroll,
)
from app.services.payroll_adjust import (
    capture_authorized,
    predecessor_block,
    restore_authorized,
    snapshot_dict,
)
from app.services.payroll_emision import build_102, build_103, employer_nit_for
from app.services.payroll_math import accrued_benefits, employee_in_period, figures_for, hours_in_month, liquidate, sunday_factor
from app.services.payroll_pay import extras_by_employee, benefits_for_year, pay_run, prima_period_key
from app.services.payroll_names import pretty_person_name, split_full_name
from app.services.payroll_pool import release_production_doc, reserve_production_doc
from app.utils.payroll_paper import build_payroll_slip_pdf
from app.utils.payroll_qr import cune_catalog_url, cune_qr_svg

router = APIRouter(dependencies=[Depends(require_nomina_enabled_for_tenant), Depends(get_admin)])

_CEDULA_LOOKUP_HITS: dict[str, deque[float]] = defaultdict(deque)


def _rate_limit_cedula_lookup(tenant_id: UUID) -> None:
    now = time.time()
    max_n = int(getattr(settings, "SARLAFT_IDENTITY_LOOKUP_MAX_PER_MINUTE", None) or 20)
    bucket = _CEDULA_LOOKUP_HITS[str(tenant_id)]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= max_n:
        raise HTTPException(
            status_code=429,
            detail="Demasiadas consultas de cédula. Espera un minuto e inténtalo de nuevo.",
        )
    bucket.append(now)


def _full_name(emp: PayrollEmployee) -> str:
    parts = [emp.first_name, emp.other_names, emp.first_surname, emp.second_surname]
    return " ".join(p.strip() for p in parts if p and str(p).strip())


def _mode(tenant: Tenant) -> str:
    value = (getattr(tenant, "payroll_mode", None) or "manual").strip().lower()
    return value if value in {"manual", "test", "production"} else "manual"


def _tenant(db: Session, user: Usuario) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant no encontrado.")
    return tenant


def _run_has_payments(db: Session, run: PayrollRun) -> bool:
    if run.paid_at or run.first_paid_at or run.second_paid_at or run.pila_paid_at:
        return True
    return (
        db.query(PayrollProvision.id)
        .filter(PayrollProvision.run_id == run.id)
        .first()
        is not None
    )


def _apply_math(slip: PayrollSlip, emp: PayrollEmployee, year: int, month: int) -> None:
    result = _math_result(slip, emp, year, month)
    slip.days_worked = result.days_worked
    slip.sueldo = result.sueldo
    slip.auxilio = result.auxilio
    slip.extra_diurna_pago = result.extra_diurna_pago
    slip.extra_nocturna_pago = result.extra_nocturna_pago
    slip.extra_domingo_pago = result.extra_domingo_pago
    slip.incapacidad = result.incapacidad_empresa
    slip.salud = result.salud
    slip.pension = result.pension
    slip.solidaridad = result.solidaridad
    slip.solidaridad_pct = result.solidaridad_pct
    slip.devengado = result.devengado
    slip.deducido = result.deducido
    slip.neto = result.neto
    slip.primera_quincena = result.primera_quincena
    slip.segunda_quincena = result.segunda_quincena
    slip.ibc = result.ibc
    slip.pila_total = result.pila_total


def _extras_pago(slip: PayrollSlip) -> int:
    return (
        int(slip.extra_diurna_pago or 0)
        + int(slip.extra_nocturna_pago or 0)
        + int(slip.extra_domingo_pago or 0)
    )


def _math_result(slip: PayrollSlip, emp: PayrollEmployee, year: int, month: int):
    return liquidate(
        salary=int(emp.salary),
        integral=bool(emp.integral_salary),
        pay_period=str(emp.pay_period or "mes"),
        year=year,
        month=month,
        entry=emp.entry_date,
        exit=emp.exit_date,
        days_touched=bool(slip.days_touched),
        days_worked=int(slip.days_worked or 0),
        extra_diurna=slip.extra_diurna or 0,
        extra_nocturna=slip.extra_nocturna or 0,
        extra_domingo=slip.extra_domingo or 0,
        incapacity_days=int(slip.incapacity_days or 0),
        loan=int(slip.loan or 0),
        libranza=int(slip.libranza or 0),
        risk_class=int(emp.risk_class or 1),
    )


def _slip_out(
    slip: PayrollSlip,
    emp: PayrollEmployee,
    year: int,
    month: int,
    extras_semester: int = 0,
    extras_year: int = 0,
) -> PayrollSlipOut:
    math = _math_result(slip, emp, year, month)
    benefits = accrued_benefits(
        salary=int(emp.salary),
        integral=bool(emp.integral_salary),
        entry=emp.entry_date,
        exit=emp.exit_date,
        year=year,
        month=month,
        extras_semester=extras_semester,
        extras_year=extras_year,
    )
    return PayrollSlipOut(
        id=slip.id,
        employee_id=emp.id,
        employee_name=_full_name(emp),
        document_number=emp.document_number,
        document_type=emp.document_type or "CC",
        cargo=emp.cargo,
        salary=int(emp.salary),
        integral_salary=bool(emp.integral_salary),
        pay_period=emp.pay_period,
        days_worked=slip.days_worked,
        days_touched=bool(slip.days_touched),
        extra_diurna=Decimal(slip.extra_diurna or 0),
        extra_nocturna=Decimal(slip.extra_nocturna or 0),
        extra_domingo=Decimal(slip.extra_domingo or 0),
        incapacity_days=slip.incapacity_days,
        loan=slip.loan,
        libranza=slip.libranza,
        sueldo=slip.sueldo,
        auxilio=slip.auxilio,
        extra_diurna_pago=slip.extra_diurna_pago,
        extra_nocturna_pago=slip.extra_nocturna_pago,
        extra_domingo_pago=slip.extra_domingo_pago,
        incapacidad=slip.incapacidad,
        salud=slip.salud,
        pension=slip.pension,
        solidaridad=slip.solidaridad,
        solidaridad_pct=math.solidaridad_pct,
        hora_ordinaria=math.hora_ordinaria,
        devengado=slip.devengado,
        deducido=slip.deducido,
        neto=slip.neto,
        primera_quincena=slip.primera_quincena,
        segunda_quincena=slip.segunda_quincena,
        ibc=slip.ibc,
        pila_pension=math.pila_pension,
        pila_arl=math.pila_arl,
        pila_caja=math.pila_caja,
        pila_salud=math.pila_salud,
        pila_sena=math.pila_sena,
        pila_icbf=math.pila_icbf,
        pila_total=slip.pila_total,
        prima_causada=benefits.prima,
        cesantias_causadas=benefits.cesantias,
        intereses_causados=benefits.intereses,
        vacaciones_causadas=benefits.vacaciones,
        vacaciones_dias=benefits.vacaciones_days,
        prima_pagada=int(slip.prima_amount or 0),
        cesantias_pagadas=int(slip.cesantias_amount or 0),
        intereses_pagados=int(slip.intereses_amount or 0),
        vacaciones_pagadas=int(slip.vacaciones_amount or 0),
        vacaciones_pagadas_dias=slip.vacaciones_days,
        status=slip.status,
        pending_adjust=bool(slip.pending_adjust),
        adjust_kind=slip.adjust_kind,
        cune=slip.cune,
        dian_note=slip.dian_note,
        emision_id=slip.emision_id,
        sequence_code=slip.sequence_code,
        issued_ambiente=slip.issued_ambiente,
        cune_qr_url=cune_catalog_url(slip.cune, ambiente=slip.issued_ambiente) if slip.cune else None,
        cune_qr_svg=cune_qr_svg(slip.cune, ambiente=slip.issued_ambiente) if slip.cune else None,
    )


def _run_out(db: Session, run: PayrollRun, tenant: Tenant) -> PayrollRunOut:
    slips = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.run_id == run.id)
        .order_by(PayrollSlip.created_at.asc())
        .all()
    )
    emp_ids = [s.employee_id for s in slips]
    employees = {
        e.id: e
        for e in db.query(PayrollEmployee).filter(PayrollEmployee.id.in_(emp_ids)).all()
    } if emp_ids else {}
    extras_sem, extras_year = extras_by_employee(db, tenant.id, run.year, run.month)
    fig = figures_for(run.year)
    provisions = db.query(PayrollProvision).filter(PayrollProvision.tenant_id == tenant.id).all()
    prima_key = prima_period_key(run.year, run.month)
    prima_paid = any(p.kind == "prima" and p.period_key == prima_key for p in provisions)
    cesantias_paid = any(p.kind == "cesantias" and p.period_key == str(run.year - 1) for p in provisions)
    intereses_paid = any(p.kind == "intereses" and p.period_key == str(run.year - 1) for p in provisions)
    prima_a_pagar = 0
    cesantias_a_pagar = 0
    intereses_a_pagar = 0
    cesantias_anio = run.year - 1 if run.month == 2 else None
    intereses_anio = run.year - 1 if run.month == 1 else None
    if run.month in (1, 2):
        try:
            prev = benefits_for_year(db, tenant, run.year - 1)
        except ValueError:
            prev = {}
        if run.month == 1:
            intereses_a_pagar = sum(int(b.intereses) for b in prev.values())
        if run.month == 2:
            cesantias_a_pagar = sum(int(b.cesantias) for b in prev.values())

    out_slips = []
    pila = pila_pension = pila_arl = pila_caja = pila_salud = pila_sena = pila_icbf = 0
    neto = devengado = deducido = primera = segunda = 0
    prima = cesantias = intereses = vacaciones = 0
    vac_days = Decimal("0")
    exonerados = True
    for slip in slips:
        emp = employees.get(slip.employee_id)
        if emp is None:
            continue
        row = _slip_out(
            slip,
            emp,
            run.year,
            run.month,
            extras_sem[emp.id],
            extras_year[emp.id],
        )
        out_slips.append(row)
        pila += int(row.pila_total or 0)
        pila_pension += int(row.pila_pension or 0)
        pila_arl += int(row.pila_arl or 0)
        pila_caja += int(row.pila_caja or 0)
        pila_salud += int(row.pila_salud or 0)
        pila_sena += int(row.pila_sena or 0)
        pila_icbf += int(row.pila_icbf or 0)
        neto += int(row.neto or 0)
        devengado += int(row.devengado or 0)
        deducido += int(row.deducido or 0)
        primera += int(row.primera_quincena or 0)
        segunda += int(row.segunda_quincena or 0)
        prima += int(row.prima_causada or 0)
        cesantias += int(row.cesantias_causadas or 0)
        intereses += int(row.intereses_causados or 0)
        vacaciones += int(row.vacaciones_causadas or 0)
        vac_days += Decimal(row.vacaciones_dias or 0)
        if int(emp.salary) >= 10 * fig.smmlv:
            exonerados = False
    if run.month in (6, 12):
        prima_a_pagar = prima
    run.pila_amount = pila
    return PayrollRunOut(
        id=run.id,
        year=run.year,
        month=run.month,
        status=run.status,
        payroll_mode=_mode(tenant),
        payroll_quota=int(getattr(tenant, "payroll_quota", 0) or 0),
        payroll_used=int(getattr(tenant, "payroll_used", 0) or 0),
        payroll_remaining=max(
            0,
            int(getattr(tenant, "payroll_quota", 0) or 0) - int(getattr(tenant, "payroll_used", 0) or 0),
        ),
        can_send_dian=_mode(tenant) in {"test", "production"},
        tenant_name=tenant.nombre_comercial or tenant.nombre or "",
        tenant_nit=tenant.nit_cda,
        slips=out_slips,
        pila_amount=pila,
        pila_pension=pila_pension,
        pila_arl=pila_arl,
        pila_caja=pila_caja,
        pila_salud=pila_salud,
        pila_sena=pila_sena,
        pila_icbf=pila_icbf,
        exonerado_parafiscales=exonerados and bool(out_slips),
        people_count=len(out_slips),
        neto_total=neto,
        devengado_total=devengado,
        deducido_total=deducido,
        primera_total=primera,
        segunda_total=segunda,
        prima_amount=prima,
        cesantias_amount=cesantias,
        intereses_amount=intereses,
        vacaciones_amount=vacaciones,
        vacaciones_days=vac_days,
        smmlv=fig.smmlv,
        auxilio_transporte=fig.auxilio,
        hours_in_month=hours_in_month(run.year, run.month),
        sunday_factor=sunday_factor(run.year, run.month),
        paid_at=run.paid_at,
        paid_from=run.paid_from,
        first_paid_at=run.first_paid_at,
        first_paid_from=run.first_paid_from,
        second_paid_at=run.second_paid_at,
        second_paid_from=run.second_paid_from,
        pila_paid_at=run.pila_paid_at,
        pila_paid_from=run.pila_paid_from,
        prima_pagada=prima_paid,
        cesantias_pagadas=cesantias_paid,
        intereses_pagados=intereses_paid,
        prima_a_pagar=prima_a_pagar,
        cesantias_a_pagar=cesantias_a_pagar,
        intereses_a_pagar=intereses_a_pagar,
        cesantias_anio=cesantias_anio,
        intereses_anio=intereses_anio,
    )


def _sync_run(db: Session, tenant: Tenant, year: int, month: int) -> PayrollRun:
    run = (
        db.query(PayrollRun)
        .filter(PayrollRun.tenant_id == tenant.id, PayrollRun.year == year, PayrollRun.month == month)
        .first()
    )
    if run is None:
        run = PayrollRun(tenant_id=tenant.id, year=year, month=month, status="abierta")
        db.add(run)
        db.flush()
    employees = db.query(PayrollEmployee).filter(PayrollEmployee.tenant_id == tenant.id).all()
    existing = {
        s.employee_id: s
        for s in db.query(PayrollSlip).filter(PayrollSlip.run_id == run.id).all()
    }
    for emp in employees:
        in_month = employee_in_period(emp.entry_date, emp.exit_date, year, month)
        slip = existing.get(emp.id)
        if not in_month:
            if slip is not None and slip.status in {"por_revisar", "comprobante", "lista"} and run.status == "abierta":
                db.delete(slip)
            continue
        if slip is None:
            if run.status != "abierta":
                continue
            slip = PayrollSlip(
                tenant_id=tenant.id,
                run_id=run.id,
                employee_id=emp.id,
                status="por_revisar",
            )
            db.add(slip)
            db.flush()
        if run.status == "abierta" and slip.status not in {"enviada", "aceptada"}:
            if slip.status == "anulada":
                slip.status = "por_revisar"
                slip.cune = None
                slip.emision_id = None
            _apply_math(slip, emp, year, month)
    return run


@router.get("/employees", response_model=list[PayrollEmployeeOut])
def list_employees(
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    query = db.query(PayrollEmployee).filter(PayrollEmployee.tenant_id == user.tenant_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            (PayrollEmployee.document_number.ilike(like))
            | (PayrollEmployee.first_name.ilike(like))
            | (PayrollEmployee.first_surname.ilike(like))
        )
    return query.order_by(PayrollEmployee.first_surname.asc(), PayrollEmployee.first_name.asc()).all()


@router.get("/employees/lookup-cedula", response_model=PayrollCedulaLookupOut)
def lookup_employee_cedula(
    document_number: str = Query(..., min_length=5, max_length=20),
    user: Usuario = Depends(get_admin),
):
    if not coresoft_enabled():
        raise HTTPException(
            status_code=503,
            detail="La consulta de cédula no está disponible.",
        )
    _rate_limit_cedula_lookup(user.tenant_id)
    try:
        data = consultar_cedula(document_number)
    except CoreSoftError as exc:
        raise HTTPException(
            status_code=502,
            detail="No se encontraron datos para esa cédula.",
        ) from exc

    first_name = pretty_person_name(data.get("primer_nombre"))
    other_names = pretty_person_name(data.get("segundo_nombre"))
    first_surname = pretty_person_name(data.get("primer_apellido"))
    second_surname = pretty_person_name(data.get("segundo_apellido"))
    full_name = pretty_person_name(data.get("full_name"))
    if not first_name or not first_surname:
        split_first, split_other, split_surname, split_second = split_full_name(full_name or "")
        first_name = first_name or pretty_person_name(split_first)
        other_names = other_names or pretty_person_name(split_other)
        first_surname = first_surname or pretty_person_name(split_surname)
        second_surname = second_surname or pretty_person_name(split_second)

    city = str(data.get("ciudad") or "").strip()
    street = str(data.get("direccion") or "").strip()
    address = ", ".join(p for p in (street, city) if p) or None
    phone = str(data.get("celular") or data.get("telefono") or "").strip() or None
    email = str(data.get("email") or "").strip().lower() or None
    return PayrollCedulaLookupOut(
        encontrado=True,
        document_number=str(data.get("doc_number") or document_number).strip() or None,
        first_name=first_name,
        other_names=other_names,
        first_surname=first_surname,
        second_surname=second_surname,
        full_name=full_name,
        phone=phone,
        email=email,
        address=address,
        cached=bool(data.get("cached")),
        fuente=str(data.get("fuente") or "coresoft_cedula"),
    )


@router.post("/employees", response_model=PayrollEmployeeOut)
def create_employee(payload: PayrollEmployeeIn, db: Session = Depends(get_db), user: Usuario = Depends(get_admin)):
    doc = payload.document_number.strip()
    exists = (
        db.query(PayrollEmployee)
        .filter(PayrollEmployee.tenant_id == user.tenant_id, PayrollEmployee.document_number == doc)
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Esa cédula ya está en la ficha.")
    emp = PayrollEmployee(tenant_id=user.tenant_id, **payload.model_dump())
    emp.document_number = doc
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return emp


@router.put("/employees/{employee_id}", response_model=PayrollEmployeeOut)
def update_employee(
    employee_id: UUID,
    payload: PayrollEmployeeIn,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    emp = (
        db.query(PayrollEmployee)
        .filter(PayrollEmployee.id == employee_id, PayrollEmployee.tenant_id == user.tenant_id)
        .first()
    )
    if emp is None:
        raise HTTPException(status_code=404, detail="Trabajador no encontrado.")
    doc = payload.document_number.strip()
    clash = (
        db.query(PayrollEmployee)
        .filter(
            PayrollEmployee.tenant_id == user.tenant_id,
            PayrollEmployee.document_number == doc,
            PayrollEmployee.id != emp.id,
        )
        .first()
    )
    if clash:
        raise HTTPException(status_code=409, detail="Esa cédula ya está en la ficha.")
    for key, value in payload.model_dump().items():
        setattr(emp, key, value)
    emp.document_number = doc
    db.commit()
    db.refresh(emp)
    return emp


@router.get("/runs/current", response_model=PayrollRunOut)
def get_or_open_run(
    year: int = Query(..., ge=2020, le=2100),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    tenant = _tenant(db, user)
    try:
        run = _sync_run(db, tenant, year, month)
        db.commit()
        db.refresh(run)
        return _run_out(db, run, tenant)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/runs/{run_id}/slips/{slip_id}", response_model=PayrollRunOut)
def patch_slip(
    run_id: UUID,
    slip_id: UUID,
    payload: PayrollSlipPatch,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    slip = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.id == slip_id, PayrollSlip.run_id == run.id, PayrollSlip.tenant_id == tenant.id)
        .first()
    )
    if slip is None:
        raise HTTPException(status_code=404, detail="Desprendible no encontrado.")
    if _run_has_payments(db, run) and slip.status not in {"aceptada", "anulada"}:
        raise HTTPException(status_code=409, detail="Ese mes ya se pagó.")
    if run.status != "abierta" and slip.status not in {"aceptada", "anulada"}:
        raise HTTPException(status_code=409, detail="Ese mes ya está cerrado. Ábrelo para corregir.")
    emp = db.query(PayrollEmployee).filter(PayrollEmployee.id == slip.employee_id).first()
    if emp is None:
        raise HTTPException(status_code=404, detail="Trabajador no encontrado.")
    if slip.status == "enviada":
        raise HTTPException(status_code=409, detail="Ese documento está en la DIAN. Espere el resultado antes de corregirlo.")
    if slip.status == "aceptada" and not snapshot_dict(slip):
        capture_authorized(slip)
    data = payload.model_dump(exclude_unset=True)
    if "days_worked" in data and data["days_worked"] is not None:
        slip.days_worked = int(data["days_worked"])
        slip.days_touched = True
    for field in ("extra_diurna", "extra_nocturna", "extra_domingo", "incapacity_days", "loan", "libranza"):
        if field in data and data[field] is not None:
            setattr(slip, field, data[field])
    try:
        _apply_math(slip, emp, run.year, run.month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if slip.status == "aceptada":
        slip.pending_adjust = True
    db.commit()
    db.refresh(run)
    return _run_out(db, run, tenant)


@router.post("/runs/{run_id}/close", response_model=PayrollRunOut)
def close_run(run_id: UUID, db: Session = Depends(get_db), user: Usuario = Depends(get_admin)):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    if run.status != "abierta":
        raise HTTPException(status_code=409, detail="Ese mes ya está cerrado.")
    slips = db.query(PayrollSlip).filter(PayrollSlip.run_id == run.id).all()
    if not slips:
        raise HTTPException(status_code=400, detail="Agrega al menos una persona para cerrar el mes.")
    closed_status = "comprobante" if _mode(tenant) == "manual" else "lista"
    for slip in slips:
        if slip.status not in {"aceptada", "enviada"}:
            slip.status = closed_status
    run.status = "cerrada"
    db.commit()
    db.refresh(run)
    return _run_out(db, run, tenant)


@router.post("/runs/{run_id}/reopen", response_model=PayrollRunOut)
def reopen_run(run_id: UUID, db: Session = Depends(get_db), user: Usuario = Depends(get_admin)):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    if _run_has_payments(db, run):
        raise HTTPException(status_code=409, detail="Ese mes ya se pagó.")
    blocked = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.run_id == run.id, PayrollSlip.status.in_(("aceptada", "enviada")))
        .first()
    )
    if blocked:
        raise HTTPException(status_code=409, detail="Ese mes ya se envió a la DIAN.")
    run.status = "abierta"
    for slip in db.query(PayrollSlip).filter(PayrollSlip.run_id == run.id).all():
        if slip.status not in {"aceptada", "enviada"}:
            slip.status = "por_revisar"
    run = _sync_run(db, tenant, run.year, run.month)
    db.commit()
    db.refresh(run)
    return _run_out(db, run, tenant)


@router.post("/runs/{run_id}/pay", response_model=PayrollRunOut)
def pay_payroll_run(
    run_id: UUID,
    payload: PayrollPayIn,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
    sucursal_id: UUID = Depends(get_active_sucursal_id),
):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    extras_sem, extras_year = extras_by_employee(db, tenant.id, run.year, run.month)
    slips = db.query(PayrollSlip).filter(PayrollSlip.run_id == run.id).all()
    emp_ids = [s.employee_id for s in slips]
    employees = {
        e.id: e
        for e in db.query(PayrollEmployee).filter(PayrollEmployee.id.in_(emp_ids)).all()
    } if emp_ids else {}
    slip_prima: dict[UUID, int] = {}
    for slip in slips:
        emp = employees.get(slip.employee_id)
        if emp is None:
            continue
        benefits = accrued_benefits(
            salary=int(emp.salary),
            integral=bool(emp.integral_salary),
            entry=emp.entry_date,
            exit=emp.exit_date,
            year=run.year,
            month=run.month,
            extras_semester=int(extras_sem.get(emp.id, 0)),
            extras_year=int(extras_year.get(emp.id, 0)),
        )
        slip_prima[emp.id] = int(benefits.prima)
    try:
        pay_run(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            run=run,
            payload=payload,
            slip_prima=slip_prima,
        )
        db.commit()
        db.refresh(run)
        return _run_out(db, run, tenant)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        db.rollback()
        raise


def _document_cune(slip: PayrollSlip, body: dict) -> str | None:
    found = extract_cunes(body)
    if not found:
        return None
    if not slip.adjust_kind:
        return found[0]
    previous = set()
    snap = snapshot_dict(slip) or {}
    for raw in (slip.prior_cune, snap.get("cune")):
        if raw:
            previous.add(str(raw).lower())
    fresh = [item for item in found if item not in previous]
    return fresh[0] if fresh else None


def _error_hint(body: dict) -> str | None:
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    raw = data.get("errors") if isinstance(data, dict) else None
    if not raw:
        return None
    text = raw if isinstance(raw, str) else str(raw)
    rules = re.findall(r"Regla:\s*[^,]{1,12},\s*Rechazo:\s*[^\"\\]{8,160}", text)
    if rules:
        return " ".join(rules)[:280]
    cleaned = " ".join(text.split())
    return cleaned[:240] if cleaned else None


def _note_rejected(body: dict) -> bool:
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    if not isinstance(data, dict):
        return False
    if data.get("isValid") is False:
        return True
    code = str(data.get("StatusCode") or data.get("statusCode") or "")
    if code in {"", "00", "0"}:
        return False
    message = str(data.get("message") or body.get("message") or "")
    return "proces" not in message.lower()


def _apply_emision_lookup(slip: PayrollSlip, body: dict, mode: str) -> None:
    note = extract_status_message(body)
    if note:
        slip.dian_note = note
    fecha, hora = extract_generation(body)
    if hora and not slip.issued_time:
        slip.issued_time = hora
    if fecha and not slip.issued_on:
        slip.issued_on = date.fromisoformat(fecha)
    cune = _document_cune(slip, body)
    if slip.adjust_kind:
        if is_rejected(body) or not is_accepted(body):
            if is_rejected(body):
                if restore_authorized(slip):
                    detail = note or "La DIAN rechazó la nota de ajuste."
                    hint = _error_hint(body)
                    if hint and hint not in detail:
                        detail = f"{detail} {hint}"
                    if "vigente" not in detail.lower():
                        detail = f"{detail} Sigue vigente el documento anterior."
                    slip.dian_note = detail[:400]
                else:
                    slip.status = "devuelta"
                    slip.adjust_kind = None
            return
        if cune:
            slip.cune = cune
            slip.issued_ambiente = 2 if mode == "test" else 1
            if slip.adjust_kind == "eliminar":
                slip.status = "anulada"
                slip.pending_adjust = False
                slip.adjust_kind = None
                slip.issued_xml = "103"
                slip.dian_snapshot = None
                return
            slip.issued_xml = "103"
            slip.adjust_kind = None
            slip.status = "aceptada"
            slip.pending_adjust = False
            capture_authorized(slip)
        return
    if is_rejected(body):
        slip.status = "devuelta"
        return
    if cune or is_accepted(body):
        if cune:
            slip.cune = cune
        slip.status = "aceptada"
        slip.pending_adjust = False
        slip.issued_ambiente = 2 if mode == "test" else 1
        if not slip.issued_xml:
            slip.issued_xml = "102"
        if slip.cune:
            capture_authorized(slip)
        return


def _emision_failure(exc: EmisionError, *, consulting: bool) -> HTTPException:
    status = 400 if exc.status_code and 400 <= int(exc.status_code) < 500 else 502
    detail = str(exc).strip()
    if status == 502 and detail.lower() in {"server error", "e-misión no respondió.", ""}:
        if consulting:
            detail = "e-Misión no pudo consultar el documento. Sigue enviado. Intente de nuevo en un momento."
        else:
            detail = "e-Misión no pudo recibir el documento. No se marcó como enviado. Intente de nuevo en un momento."
    return HTTPException(status_code=status, detail=detail)


def _send_one_slip(db: Session, tenant: Tenant, run: PayrollRun, slip: PayrollSlip, emp: PayrollEmployee) -> None:
    mode = _mode(tenant)
    if mode not in {"test", "production"}:
        raise HTTPException(
            status_code=409,
            detail="La nómina electrónica de este CDA aún no está activada.",
        )
    if run.status != "cerrada":
        raise HTTPException(status_code=409, detail="Cierre el mes antes de enviarlo a la DIAN.")
    if slip.status == "aceptada":
        raise HTTPException(status_code=409, detail="Ese documento ya fue aceptado.")
    if not emision_ready():
        raise HTTPException(status_code=503, detail="Faltan las credenciales de e-Misión en el servidor.")
    if slip.status == "enviada" and slip.emision_id:
        prev = slip.status
        try:
            body = get_payroll(slip.emision_id, mode=mode)
            _apply_emision_lookup(slip, body, mode)
        except EmisionError as exc:
            raise _emision_failure(exc, consulting=True) from exc
        if mode == "production" and prev != "devuelta" and slip.status == "devuelta":
            release_production_doc(tenant)
        return
    reserved = False
    if mode == "production":
        try:
            reserve_production_doc(tenant)
            reserved = True
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    consecutive = int(tenant.payroll_documents or 0) + 1
    try:
        payload = build_102(
            tenant=tenant,
            emp=emp,
            slip=slip,
            year=run.year,
            month=run.month,
            consecutive=consecutive,
            mode=mode,
        )
        body = post_payroll(payload, mode=mode)
    except ValueError as exc:
        if reserved:
            release_production_doc(tenant)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmisionError as exc:
        if reserved:
            release_production_doc(tenant)
        raise _emision_failure(exc, consulting=False) from exc
    emision_id = extract_id(body)
    prefix = (payload.get("payroll") or {}).get("numero_secuencia_xml") or {}
    info = (payload.get("payroll") or {}).get("informacion_general") or {}
    slip.emision_id = emision_id
    slip.sequence_code = f"{prefix.get('prefijo') or ''}{prefix.get('consecutivo') or ''}"
    slip.status = "enviada"
    slip.cune = None
    slip.dian_note = None
    slip.adjust_kind = None
    slip.pending_adjust = False
    slip.issued_on = date.today()
    slip.issued_time = str(info.get("hora_gen") or "")[:8] or None
    slip.issued_xml = "102"
    slip.issued_ambiente = 2 if mode == "test" else 1
    tenant.payroll_documents = consecutive
    if emision_id:
        try:
            looked = get_payroll(emision_id, mode=mode)
            _apply_emision_lookup(slip, looked, mode)
        except EmisionError:
            pass
    if reserved and slip.status == "devuelta":
        release_production_doc(tenant)


def _send_adjustment(
    db: Session,
    tenant: Tenant,
    run: PayrollRun,
    slip: PayrollSlip,
    emp: PayrollEmployee,
    kind: str,
) -> None:
    mode = _mode(tenant)
    if mode not in {"test", "production"}:
        raise HTTPException(status_code=409, detail="La nómina electrónica de este CDA aún no está activada.")
    if run.status != "cerrada":
        raise HTTPException(status_code=409, detail="Cierre el mes antes de enviar la nota de ajuste.")
    if slip.status != "aceptada" or not slip.cune:
        raise HTTPException(status_code=409, detail="Solo se ajusta un documento que la DIAN ya autorizó.")
    if kind == "reemplazar" and not slip.pending_adjust:
        raise HTTPException(status_code=409, detail="Guarde la corrección antes de enviar la nota de ajuste.")
    if not emision_ready():
        raise HTTPException(status_code=503, detail="Faltan las credenciales de e-Misión en el servidor.")
    if slip.emision_id and not slip.issued_time:
        try:
            looked = get_payroll(slip.emision_id, mode=mode)
            fecha, hora = extract_generation(looked)
            if hora:
                slip.issued_time = hora
            if fecha and not slip.issued_on:
                slip.issued_on = date.fromisoformat(fecha)
        except EmisionError:
            pass
    if not slip.issued_time or not slip.issued_on:
        raise HTTPException(
            status_code=409,
            detail="No tenemos la hora en que la DIAN autorizó ese documento. No se envió la nota.",
        )
    if kind == "eliminar" and not snapshot_dict(slip):
        capture_authorized(slip)
    if not snapshot_dict(slip):
        raise HTTPException(status_code=409, detail="No quedó copia del documento autorizado. No se puede armar la nota.")
    prefix = (settings.EMISION_PREFIX or "NDX").strip() or "NDX"
    pin = (settings.EMISION_SOFTWARE_PIN or "").strip()
    predecessor = predecessor_block(
        slip,
        emp,
        employer_nit=employer_nit_for(tenant, mode),
        software_pin=pin,
        prefix=prefix,
    )
    reserved = False
    if mode == "production":
        try:
            reserve_production_doc(tenant)
            reserved = True
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    consecutive = int(tenant.payroll_documents or 0) + 1
    try:
        payload = build_103(
            tenant=tenant,
            emp=emp,
            slip=slip,
            year=run.year,
            month=run.month,
            consecutive=consecutive,
            mode=mode,
            kind=kind,
            predecessor=predecessor,
        )
        body = post_payroll(payload, mode=mode)
    except ValueError as exc:
        if reserved:
            release_production_doc(tenant)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmisionError as exc:
        if reserved:
            release_production_doc(tenant)
        status = 400 if exc.status_code and 400 <= int(exc.status_code) < 500 else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    ajuste = (payload.get("payroll") or {}).get("ajuste") or {}
    seq = ajuste.get("numero_secuencia_xml") or {}
    info = ajuste.get("informacion_general") or {}
    slip.prior_cune = slip.cune
    slip.prior_sequence = slip.sequence_code
    slip.prior_emision = slip.emision_id
    slip.prior_issued_on = slip.issued_on
    slip.prior_issued_time = slip.issued_time
    slip.prior_ambiente = slip.issued_ambiente
    slip.adjust_kind = kind
    slip.pending_adjust = True
    slip.cune = None
    slip.emision_id = extract_id(body)
    slip.sequence_code = f"{seq.get('prefijo') or ''}{seq.get('consecutivo') or ''}"
    slip.status = "enviada"
    slip.issued_on = date.today()
    slip.issued_time = str(info.get("hora_gen") or "")[:8] or None
    slip.issued_ambiente = 2 if mode == "test" else 1
    tenant.payroll_documents = consecutive
    if slip.emision_id:
        try:
            looked = get_payroll(slip.emision_id, mode=mode)
            _apply_emision_lookup(slip, looked, mode)
        except EmisionError:
            pass
    restored = slip.status == "aceptada" and slip.cune and slip.prior_cune and slip.cune == slip.prior_cune
    if reserved and (slip.status == "devuelta" or restored):
        release_production_doc(tenant)


@router.post("/runs/{run_id}/slips/{slip_id}/adjust", response_model=PayrollRunOut)
def adjust_slip_103(
    run_id: UUID,
    slip_id: UUID,
    payload: PayrollAdjustIn,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    slip = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.id == slip_id, PayrollSlip.run_id == run.id, PayrollSlip.tenant_id == tenant.id)
        .first()
    )
    if slip is None:
        raise HTTPException(status_code=404, detail="Desprendible no encontrado.")
    emp = db.query(PayrollEmployee).filter(PayrollEmployee.id == slip.employee_id).first()
    if emp is None:
        raise HTTPException(status_code=404, detail="Trabajador no encontrado.")
    _send_adjustment(db, tenant, run, slip, emp, payload.kind)
    db.commit()
    db.refresh(run)
    return _run_out(db, run, tenant)


@router.patch("/mode", response_model=PayrollRunOut)
def set_payroll_mode(
    payload: PayrollModeIn,
    year: int = Query(..., ge=2020, le=2100),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    del payload, year, month, db, user
    raise HTTPException(
        status_code=403,
        detail="El ambiente de nómina electrónica se configura en el backoffice de CDASoft.",
    )


@router.post("/runs/{run_id}/slips/{slip_id}/send", response_model=PayrollRunOut)
def send_slip_102(
    run_id: UUID,
    slip_id: UUID,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    slip = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.id == slip_id, PayrollSlip.run_id == run.id, PayrollSlip.tenant_id == tenant.id)
        .first()
    )
    if slip is None:
        raise HTTPException(status_code=404, detail="Desprendible no encontrado.")
    emp = db.query(PayrollEmployee).filter(PayrollEmployee.id == slip.employee_id).first()
    if emp is None:
        raise HTTPException(status_code=404, detail="Trabajador no encontrado.")
    _send_one_slip(db, tenant, run, slip, emp)
    db.commit()
    db.refresh(run)
    return _run_out(db, run, tenant)


@router.post("/runs/{run_id}/send", response_model=PayrollRunOut)
def send_run_102(run_id: UUID, db: Session = Depends(get_db), user: Usuario = Depends(get_admin)):
    tenant = _tenant(db, user)
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Mes no encontrado.")
    slips = db.query(PayrollSlip).filter(PayrollSlip.run_id == run.id).all()
    employees = {
        e.id: e
        for e in db.query(PayrollEmployee)
        .filter(PayrollEmployee.id.in_([s.employee_id for s in slips]))
        .all()
    } if slips else {}
    sent = 0
    last_error: HTTPException | None = None
    for slip in slips:
        if slip.status in {"aceptada", "anulada"}:
            continue
        emp = employees.get(slip.employee_id)
        if emp is None:
            continue
        try:
            _send_one_slip(db, tenant, run, slip, emp)
            db.commit()
            sent += 1
        except HTTPException as exc:
            db.rollback()
            last_error = exc
            if sent == 0:
                raise
            break
    db.refresh(run)
    if sent == 0 and last_error is not None:
        raise last_error
    return _run_out(db, run, tenant)


@router.get("/runs/{run_id}/slips/{slip_id}/pdf")
def download_slip_pdf(
    run_id: UUID,
    slip_id: UUID,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    tenant = _tenant(db, user)
    slip = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.id == slip_id, PayrollSlip.run_id == run_id, PayrollSlip.tenant_id == tenant.id)
        .first()
    )
    if slip is None:
        raise HTTPException(status_code=404, detail="Desprendible no encontrado.")
    emp = db.query(PayrollEmployee).filter(PayrollEmployee.id == slip.employee_id).first()
    if emp is None:
        raise HTTPException(status_code=404, detail="Trabajador no encontrado.")
    run = db.query(PayrollRun).filter(PayrollRun.id == run_id).first()
    extras = int(slip.extra_diurna_pago) + int(slip.extra_nocturna_pago) + int(slip.extra_domingo_pago)
    pdf = build_payroll_slip_pdf(
        tenant_name=tenant.nombre_comercial or tenant.nombre,
        nit=tenant.nit_cda,
        year=run.year if run else 0,
        month=run.month if run else 0,
        employee_name=_full_name(emp),
        document_label=f"{emp.document_type} {emp.document_number}",
        cargo=emp.cargo,
        pay_period=emp.pay_period,
        status=slip.status,
        cune=slip.cune,
        issued_ambiente=slip.issued_ambiente,
        sueldo=slip.sueldo,
        auxilio=slip.auxilio,
        extras=extras,
        incapacidad=slip.incapacidad,
        salud=slip.salud,
        pension=slip.pension,
        solidaridad=slip.solidaridad,
        prestamo=slip.loan,
        libranza=slip.libranza,
        devengado=slip.devengado,
        deducido=slip.deducido,
        neto=slip.neto,
        primera=slip.primera_quincena,
        segunda=slip.segunda_quincena,
        days_worked=slip.days_worked,
    )
    filename = f"desprendible-{emp.document_number}-{run.year if run else ''}-{run.month if run else 0:02d}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/meta")
def payroll_meta(
    year: int | None = Query(default=None, ge=2020, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_admin),
):
    tenant = _tenant(db, user)
    today = date.today()
    y = year or today.year
    m = month or today.month
    out = {
        "payroll_mode": _mode(tenant),
        "year": y,
        "month": m,
        "days_in_calendar_month": monthrange(y, m)[1],
        "hours_in_month": hours_in_month(y, m),
        "sunday_factor": str(sunday_factor(y, m)),
    }
    try:
        fig = figures_for(y)
        out["smmlv"] = fig.smmlv
        out["auxilio_transporte"] = fig.auxilio
        out["decree_smmlv"] = fig.decree_smmlv
        out["decree_auxilio"] = fig.decree_auxilio
    except ValueError as exc:
        out["smmlv"] = None
        out["auxilio_transporte"] = None
        out["figures_error"] = str(exc)
    return out
