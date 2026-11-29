from __future__ import annotations

from calendar import monthrange
from collections import defaultdict, deque
from datetime import date
from decimal import Decimal
import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_admin, get_db, require_nomina_enabled_for_tenant
from app.integrations.coresoft_http import CoreSoftError, coresoft_enabled
from app.integrations.coresoft_sarlaft import consultar_cedula
from app.models.payroll import PayrollEmployee, PayrollRun, PayrollSlip
from app.models.tenant import Tenant
from app.models.usuario import Usuario
from app.schemas.payroll import (
    PayrollCedulaLookupOut,
    PayrollEmployeeIn,
    PayrollEmployeeOut,
    PayrollRunOut,
    PayrollSlipOut,
    PayrollSlipPatch,
)
from app.services.payroll_math import SMMLV, accrued_benefits, employee_in_period, liquidate
from app.services.payroll_names import pretty_person_name, split_full_name
from app.utils.payroll_paper import build_payroll_slip_pdf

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
        status=slip.status,
        pending_adjust=bool(slip.pending_adjust),
        cune=slip.cune,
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
    year_runs = (
        db.query(PayrollRun)
        .filter(PayrollRun.tenant_id == tenant.id, PayrollRun.year == run.year, PayrollRun.month <= run.month)
        .all()
    )
    month_by_run = {r.id: r.month for r in year_runs}
    history = (
        db.query(PayrollSlip).filter(PayrollSlip.run_id.in_([r.id for r in year_runs])).all()
        if year_runs
        else []
    )
    extras_sem: dict[UUID, int] = defaultdict(int)
    extras_year: dict[UUID, int] = defaultdict(int)
    sem_start = 1 if run.month <= 6 else 7
    for hist in history:
        month_n = month_by_run.get(hist.run_id)
        if month_n is None:
            continue
        extras = _extras_pago(hist)
        extras_year[hist.employee_id] += extras
        if month_n >= sem_start:
            extras_sem[hist.employee_id] += extras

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
        if int(emp.salary) >= 10 * SMMLV:
            exonerados = False
    run.pila_amount = pila
    return PayrollRunOut(
        id=run.id,
        year=run.year,
        month=run.month,
        status=run.status,
        payroll_mode=_mode(tenant),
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
        paid_at=run.paid_at,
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
    if run.paid_at or run.first_paid_at or run.pila_paid_at:
        raise HTTPException(status_code=409, detail="Ese mes ya se pagó.")
    slip = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.id == slip_id, PayrollSlip.run_id == run.id, PayrollSlip.tenant_id == tenant.id)
        .first()
    )
    if slip is None:
        raise HTTPException(status_code=404, detail="Desprendible no encontrado.")
    if run.status != "abierta" and slip.status not in {"aceptada"}:
        raise HTTPException(status_code=409, detail="Ese mes ya está cerrado. Ábrelo para corregir.")
    emp = db.query(PayrollEmployee).filter(PayrollEmployee.id == slip.employee_id).first()
    if emp is None:
        raise HTTPException(status_code=404, detail="Trabajador no encontrado.")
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
    if run.paid_at or run.first_paid_at or run.pila_paid_at:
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
def payroll_meta(db: Session = Depends(get_db), user: Usuario = Depends(get_admin)):
    tenant = _tenant(db, user)
    today = date.today()
    return {
        "payroll_mode": _mode(tenant),
        "year": today.year,
        "month": today.month,
        "days_in_calendar_month": monthrange(today.year, today.month)[1],
    }
