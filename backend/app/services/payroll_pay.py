"""Pagos de nómina desde recaudo electrónico. Nunca desde la caja fuerte."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.payroll import PayrollEmployee, PayrollProvision, PayrollRun, PayrollSlip
from app.models.recaudo import MovimientoRecaudo
from app.models.tenant import Tenant
from app.models.tesoreria import (
    CategoriaEgresoTesoreria,
    MetodoPagoTesoreria,
    MovimientoTesoreria,
    TipoMovimientoTesoreria,
)
from app.models.usuario import Usuario
from app.schemas.payroll import PayrollPayIn
from app.services.payroll_math import accrued_benefits, figures_for, peso
from app.services.recaudo import plan_movimiento_fuente_recaudo, saldos_por_destino

MONTHS_ES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

DOC_TIPO = {"CC": "C.C", "CE": "C.E", "PPT": "PASAPORTE"}
CLOSED_KINDS = frozenset({"mes", "segunda", "pila", "prima", "cesantias", "intereses"})


def extras_by_employee(db: Session, tenant_id: UUID, year: int, month_to: int) -> tuple[dict[UUID, int], dict[UUID, int]]:
    year_runs = (
        db.query(PayrollRun)
        .filter(PayrollRun.tenant_id == tenant_id, PayrollRun.year == year, PayrollRun.month <= month_to)
        .all()
    )
    month_by_run = {r.id: r.month for r in year_runs}
    history = (
        db.query(PayrollSlip).filter(PayrollSlip.run_id.in_([r.id for r in year_runs])).all()
        if year_runs
        else []
    )
    extras_sem: dict[UUID, int] = {}
    extras_year: dict[UUID, int] = {}
    sem_start = 1 if month_to <= 6 else 7
    for hist in history:
        month_n = month_by_run.get(hist.run_id)
        if month_n is None:
            continue
        extras = (
            int(hist.extra_diurna_pago or 0)
            + int(hist.extra_nocturna_pago or 0)
            + int(hist.extra_domingo_pago or 0)
        )
        extras_year[hist.employee_id] = extras_year.get(hist.employee_id, 0) + extras
        if month_n >= sem_start:
            extras_sem[hist.employee_id] = extras_sem.get(hist.employee_id, 0) + extras
    return extras_sem, extras_year


def last_month_in_year(entry: date, exit: date | None, year: int) -> int | None:
    if entry.year > year:
        return None
    if exit is not None and exit.year < year:
        return None
    if exit is not None and exit.year == year:
        return exit.month
    return 12


def benefits_for_year(db: Session, tenant: Tenant, year: int) -> dict[UUID, object]:
    figures_for(year)
    employees = db.query(PayrollEmployee).filter(PayrollEmployee.tenant_id == tenant.id).all()
    _, extras_year = extras_by_employee(db, tenant.id, year, 12)
    out: dict[UUID, object] = {}
    for emp in employees:
        month_end = last_month_in_year(emp.entry_date, emp.exit_date, year)
        if month_end is None:
            continue
        out[emp.id] = accrued_benefits(
            salary=int(emp.salary),
            integral=bool(emp.integral_salary),
            entry=emp.entry_date,
            exit=emp.exit_date,
            year=year,
            month=month_end,
            extras_semester=0,
            extras_year=int(extras_year.get(emp.id, 0)),
        )
    return out


def _month_label(year: int, month: int) -> str:
    return f"{MONTHS_ES[month - 1]} {year}"


def _tenant_beneficiary(tenant: Tenant) -> tuple[str, str, str]:
    nombre = (tenant.nombre_comercial or tenant.nombre or "CDA").strip() or "CDA"
    nit = "".join(ch for ch in str(tenant.nit_cda or "") if ch.isdigit())
    if len(nit) < 4:
        nit = "9000000000"
    return nombre, "NIT", nit


def _employee_beneficiary(emp: PayrollEmployee) -> tuple[str, str, str]:
    parts = [emp.first_name, emp.other_names, emp.first_surname, emp.second_surname]
    nombre = " ".join(p.strip() for p in parts if p and str(p).strip()) or "Trabajador"
    tipo = DOC_TIPO.get((emp.document_type or "CC").upper(), "C.C")
    numero = "".join(ch for ch in str(emp.document_number or "") if ch.isalnum())
    if len(numero) < 4:
        raise HTTPException(status_code=400, detail="Esa ficha no tiene un documento válido para tesorería.")
    return nombre, tipo, numero


def _recaudo_saldo(db: Session, tenant_id: UUID, sucursal_id: UUID, destino: str) -> Decimal:
    rows = (
        db.query(MovimientoRecaudo)
        .filter(
            MovimientoRecaudo.tenant_id == tenant_id,
            MovimientoRecaudo.sucursal_id == sucursal_id,
            MovimientoRecaudo.anulado.is_(False),
        )
        .all()
    )
    return saldos_por_destino(rows).get(destino, Decimal(0))


def _write_egreso(
    db: Session,
    *,
    tenant: Tenant,
    user: Usuario,
    sucursal_id: UUID,
    paid_from: str,
    amount: int,
    concepto: str,
    beneficiario: str,
    tipo_id: str,
    numero_id: str,
) -> MovimientoTesoreria:
    if amount <= 0:
        raise HTTPException(status_code=400, detail="No hay un valor para pagar.")
    if paid_from not in {"cuenta_principal", "nequi", "daviplata"}:
        raise HTTPException(
            status_code=400,
            detail="La nómina se paga desde la cuenta principal, Nequi o Daviplata. No desde la caja fuerte.",
        )
    saldo = _recaudo_saldo(db, tenant.id, sucursal_id, paid_from)
    plan_movimiento_fuente_recaudo(paid_from, "egreso", amount, saldo)
    now = datetime.now(timezone.utc)
    movimiento = MovimientoTesoreria(
        tenant_id=tenant.id,
        sucursal_id=sucursal_id,
        tipo=TipoMovimientoTesoreria("egreso"),
        categoria_egreso=CategoriaEgresoTesoreria("nomina"),
        monto=-Decimal(amount),
        concepto=concepto,
        metodo_pago=MetodoPagoTesoreria(paid_from),
        fecha_movimiento=now,
        created_by=user.id,
        beneficiario=beneficiario,
        beneficiario_tipo_identificacion=tipo_id,
        beneficiario_numero_identificacion=numero_id,
    )
    db.add(movimiento)
    db.flush()
    fm = now.replace(tzinfo=None)
    db.add(
        MovimientoRecaudo(
            tenant_id=tenant.id,
            sucursal_id=sucursal_id,
            destino=paid_from,
            origen="tesoreria",
            tipo="egreso",
            monto=Decimal(amount),
            concepto=f"{beneficiario} · {concepto}",
            movimiento_tesoreria_id=movimiento.id,
            fecha_movimiento=fm,
            created_by=user.id,
        )
    )
    return movimiento


def _provision(db: Session, tenant_id: UUID, kind: str, period_key: str) -> PayrollProvision | None:
    return (
        db.query(PayrollProvision)
        .filter(
            PayrollProvision.tenant_id == tenant_id,
            PayrollProvision.kind == kind,
            PayrollProvision.period_key == period_key,
        )
        .first()
    )


def prima_period_key(year: int, month: int) -> str:
    return f"{year}-1" if month <= 6 else f"{year}-2"


def pay_run(
    db: Session,
    *,
    tenant: Tenant,
    user: Usuario,
    sucursal_id: UUID,
    run: PayrollRun,
    payload: PayrollPayIn,
    slip_prima: dict[UUID, int],
) -> None:
    kind = payload.kind
    paid_from = payload.paid_from
    figures_for(run.year)
    label = _month_label(run.year, run.month)
    if kind in CLOSED_KINDS and run.status != "cerrada":
        raise HTTPException(status_code=409, detail="Cierre el mes antes de pagar eso.")

    slips = db.query(PayrollSlip).filter(PayrollSlip.run_id == run.id).all()
    if not slips:
        raise HTTPException(status_code=400, detail="No hay personas en este mes.")
    emp_ids = [s.employee_id for s in slips]
    employees = {
        e.id: e
        for e in db.query(PayrollEmployee).filter(PayrollEmployee.id.in_(emp_ids)).all()
    }
    ben_nombre, ben_tipo, ben_num = _tenant_beneficiary(tenant)

    if kind == "mes":
        if run.first_paid_at:
            raise HTTPException(
                status_code=409,
                detail="Ya se pagó la primera quincena. Pague la segunda; no el mes completo.",
            )
        if run.paid_at:
            raise HTTPException(status_code=409, detail="El neto de este mes ya se pagó.")
        amount = sum(int(s.neto or 0) for s in slips)
        _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=f"Nómina {label}",
            beneficiario=ben_nombre,
            tipo_id=ben_tipo,
            numero_id=ben_num,
        )
        now = datetime.now(timezone.utc)
        run.paid_at = now
        run.paid_from = paid_from
        return

    if kind == "primera":
        if run.paid_at:
            raise HTTPException(status_code=409, detail="El neto de este mes ya se pagó.")
        if run.first_paid_at:
            raise HTTPException(status_code=409, detail="La primera quincena ya se pagó.")
        amount = sum(int(s.primera_quincena or 0) for s in slips)
        _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=f"Primera quincena {label}",
            beneficiario=ben_nombre,
            tipo_id=ben_tipo,
            numero_id=ben_num,
        )
        run.first_paid_at = datetime.now(timezone.utc)
        run.first_paid_from = paid_from
        return

    if kind == "segunda":
        if run.paid_at:
            raise HTTPException(status_code=409, detail="El neto de este mes ya se pagó.")
        if not run.first_paid_at:
            raise HTTPException(status_code=409, detail="Pague primero la primera quincena.")
        if run.second_paid_at:
            raise HTTPException(status_code=409, detail="La segunda quincena ya se pagó.")
        amount = sum(int(s.segunda_quincena or 0) for s in slips)
        _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=f"Segunda quincena {label}",
            beneficiario=ben_nombre,
            tipo_id=ben_tipo,
            numero_id=ben_num,
        )
        now = datetime.now(timezone.utc)
        run.second_paid_at = now
        run.second_paid_from = paid_from
        run.paid_at = now
        run.paid_from = paid_from
        return

    if kind == "pila":
        if run.pila_paid_at:
            raise HTTPException(status_code=409, detail="La PILA de este mes ya se pagó.")
        amount = sum(int(s.pila_total or 0) for s in slips)
        mov = _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=f"PILA empleador {label}",
            beneficiario=ben_nombre,
            tipo_id=ben_tipo,
            numero_id=ben_num,
        )
        run.pila_paid_at = datetime.now(timezone.utc)
        run.pila_paid_from = paid_from
        run.pila_amount = amount
        _ = mov
        return

    if kind == "prima":
        if run.month not in (6, 12):
            raise HTTPException(status_code=400, detail="La prima se paga en junio o en diciembre.")
        period_key = prima_period_key(run.year, run.month)
        if _provision(db, tenant.id, "prima", period_key):
            raise HTTPException(status_code=409, detail="La prima de ese semestre ya se pagó.")
        amount = 0
        for slip in slips:
            value = int(slip_prima.get(slip.employee_id, 0))
            slip.prima_amount = value
            slip.prima_days = 180 if run.month in (6, 12) else None
            amount += value
        mov = _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=f"Prima de servicios {period_key}",
            beneficiario=ben_nombre,
            tipo_id=ben_tipo,
            numero_id=ben_num,
        )
        db.add(
            PayrollProvision(
                tenant_id=tenant.id,
                kind="prima",
                period_key=period_key,
                amount=amount,
                paid_at=datetime.now(timezone.utc),
                paid_from=paid_from,
                tesoreria_id=mov.id,
                run_id=run.id,
            )
        )
        return

    if kind in ("cesantias", "intereses"):
        if kind == "cesantias" and run.month != 2:
            raise HTTPException(status_code=400, detail="Las cesantías se pagan en febrero, del año anterior.")
        if kind == "intereses" and run.month != 1:
            raise HTTPException(status_code=400, detail="Los intereses de cesantías se pagan en enero, del año anterior.")
        prev = run.year - 1
        period_key = str(prev)
        if _provision(db, tenant.id, kind, period_key):
            already = "Las cesantías" if kind == "cesantias" else "Los intereses"
            raise HTTPException(status_code=409, detail=f"{already} de {prev} ya se pagaron.")
        snapshot = benefits_for_year(db, tenant, prev)
        amount = 0
        by_emp = {s.employee_id: s for s in slips}
        for emp_id, benefits in snapshot.items():
            value = int(benefits.cesantias if kind == "cesantias" else benefits.intereses)
            amount += value
            slip = by_emp.get(emp_id)
            if slip is not None:
                if kind == "cesantias":
                    slip.cesantias_amount = value
                else:
                    slip.intereses_amount = value
        concepto = f"Cesantías {prev}" if kind == "cesantias" else f"Intereses de cesantías {prev}"
        mov = _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=concepto,
            beneficiario=ben_nombre,
            tipo_id=ben_tipo,
            numero_id=ben_num,
        )
        db.add(
            PayrollProvision(
                tenant_id=tenant.id,
                kind=kind,
                period_key=period_key,
                amount=amount,
                paid_at=datetime.now(timezone.utc),
                paid_from=paid_from,
                tesoreria_id=mov.id,
                run_id=run.id,
            )
        )
        return

    if kind == "vacaciones":
        if payload.employee_id is None or payload.vacaciones_days is None:
            raise HTTPException(status_code=400, detail="Indique la persona y los días de vacaciones.")
        emp = employees.get(payload.employee_id)
        slip = next((s for s in slips if s.employee_id == payload.employee_id), None)
        if emp is None or slip is None:
            raise HTTPException(status_code=404, detail="Esa persona no está en este mes.")
        period_key = f"{run.id}:{emp.id}"
        if _provision(db, tenant.id, "vacaciones", period_key):
            raise HTTPException(status_code=409, detail="Las vacaciones de esa persona en este mes ya se pagaron.")
        days = int(payload.vacaciones_days)
        start = payload.vacaciones_start
        end = payload.vacaciones_end
        if start and (start.year != run.year or start.month != run.month):
            raise HTTPException(status_code=400, detail="La fecha de inicio debe caer en el mes que está viendo.")
        if end and start and end < start:
            raise HTTPException(status_code=400, detail="La fecha final no puede ser anterior al inicio.")
        amount = peso(Decimal(int(emp.salary)) * Decimal(days) / Decimal(30))
        ben_n, ben_t, ben_i = _employee_beneficiary(emp)
        mov = _write_egreso(
            db,
            tenant=tenant,
            user=user,
            sucursal_id=sucursal_id,
            paid_from=paid_from,
            amount=amount,
            concepto=f"Vacaciones {emp.first_surname} {label}",
            beneficiario=ben_n,
            tipo_id=ben_t,
            numero_id=ben_i,
        )
        slip.vacaciones_amount = amount
        slip.vacaciones_days = days
        slip.vacaciones_start = start
        slip.vacaciones_end = end
        db.add(
            PayrollProvision(
                tenant_id=tenant.id,
                kind="vacaciones",
                period_key=period_key,
                amount=amount,
                paid_at=datetime.now(timezone.utc),
                paid_from=paid_from,
                tesoreria_id=mov.id,
                run_id=run.id,
                employee_id=emp.id,
            )
        )
        return

    raise HTTPException(status_code=400, detail="Tipo de pago no válido.")
