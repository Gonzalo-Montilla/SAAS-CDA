"""Plan e-Misión (métricas SaaS) y cupo/ambiente de nómina por CDA."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from uuid import UUID

from app.core.deps import get_db, require_saas_role
from app.models.payroll import PayrollRun, PayrollSlip
from app.models.saas_user import SaaSUser
from app.models.tenant import Tenant
from app.services.payroll_pool import assert_quota, get_or_create_pool, snapshot

router = APIRouter()

_SAAS_ROLES = ["owner", "comercial", "soporte"]
_SAAS_WRITE = ["owner", "comercial"]


class PayrollTenantRow(BaseModel):
    tenant_id: str
    slug: str
    nombre: str
    nomina_enabled: bool
    payroll_mode: str
    payroll_quota: int
    payroll_used: int
    payroll_remaining: int


class PayrollPoolOut(BaseModel):
    total_documents: int
    expires_on: date | None = None
    assigned: int
    used: int
    available: int
    remaining_in_pool: int
    by_tenant: list[PayrollTenantRow] = []


class PayrollPoolPatch(BaseModel):
    total_documents: int | None = Field(default=None, ge=0, le=1_000_000)
    expires_on: date | None = None


class TenantPayrollOut(BaseModel):
    nomina_enabled: bool
    payroll_mode: str
    payroll_quota: int
    payroll_used: int
    payroll_remaining: int
    nit_cda: str | None = None
    pool: PayrollPoolOut


class TenantPayrollPatch(BaseModel):
    nomina_enabled: bool | None = None
    payroll_mode: str | None = Field(default=None, pattern="^(manual|test|production)$")
    payroll_quota: int | None = Field(default=None, ge=0, le=1_000_000)


def _pool_out(db: Session, *, with_tenants: bool = False) -> PayrollPoolOut:
    return PayrollPoolOut(**snapshot(db, with_tenants=with_tenants))


def _tenant_or_404(db: Session, tenant_id: str) -> Tenant:
    try:
        tenant_uuid = UUID(tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID de tenant inválido") from exc
    tenant = db.query(Tenant).filter(Tenant.id == tenant_uuid).first()
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")
    return tenant


def _mode(tenant: Tenant) -> str:
    value = (getattr(tenant, "payroll_mode", None) or "manual").strip().lower()
    return value if value in {"manual", "test", "production"} else "manual"


def _tenant_out(db: Session, tenant: Tenant) -> TenantPayrollOut:
    quota = int(getattr(tenant, "payroll_quota", 0) or 0)
    used = int(getattr(tenant, "payroll_used", 0) or 0)
    return TenantPayrollOut(
        nomina_enabled=bool(getattr(tenant, "nomina_enabled", False)),
        payroll_mode=_mode(tenant),
        payroll_quota=quota,
        payroll_used=used,
        payroll_remaining=max(0, quota - used),
        nit_cda=tenant.nit_cda,
        pool=_pool_out(db),
    )


def _sync_closed_slips(db: Session, tenant: Tenant, mode: str) -> None:
    closed_status = "comprobante" if mode == "manual" else "lista"
    run_ids = [
        row.id
        for row in db.query(PayrollRun.id)
        .filter(PayrollRun.tenant_id == tenant.id, PayrollRun.status == "cerrada")
        .all()
    ]
    if not run_ids:
        return
    slips = (
        db.query(PayrollSlip)
        .filter(PayrollSlip.run_id.in_(run_ids), PayrollSlip.status.in_(("comprobante", "lista", "por_revisar")))
        .all()
    )
    for slip in slips:
        slip.status = closed_status


@router.get("/payroll-pool", response_model=PayrollPoolOut)
def get_payroll_pool(
    db: Session = Depends(get_db),
    _: SaaSUser = Depends(require_saas_role(_SAAS_ROLES)),
):
    out = _pool_out(db, with_tenants=True)
    db.commit()
    return out


@router.patch("/payroll-pool", response_model=PayrollPoolOut)
def patch_payroll_pool(
    body: PayrollPoolPatch,
    db: Session = Depends(get_db),
    _: SaaSUser = Depends(require_saas_role(_SAAS_WRITE)),
):
    pool = get_or_create_pool(db)
    data = body.model_dump(exclude_unset=True)
    if "total_documents" in data and data["total_documents"] is not None:
        snap = snapshot(db)
        new_total = int(data["total_documents"])
        if new_total < snap["assigned"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Ya hay {snap['assigned']} documentos asignados a los CDA. "
                    "Suba la bolsa o baje cupos antes de reducirla."
                ),
            )
        pool.total_documents = new_total
    if "expires_on" in data:
        pool.expires_on = data["expires_on"]
    db.commit()
    return _pool_out(db, with_tenants=True)


@router.get("/tenants/{tenant_id}/payroll", response_model=TenantPayrollOut)
def get_tenant_payroll(
    tenant_id: str,
    db: Session = Depends(get_db),
    _: SaaSUser = Depends(require_saas_role(_SAAS_ROLES)),
):
    out = _tenant_out(db, _tenant_or_404(db, tenant_id))
    db.commit()
    return out


@router.patch("/tenants/{tenant_id}/payroll", response_model=TenantPayrollOut)
def patch_tenant_payroll(
    tenant_id: str,
    body: TenantPayrollPatch,
    db: Session = Depends(get_db),
    _: SaaSUser = Depends(require_saas_role(_SAAS_WRITE)),
):
    tenant = _tenant_or_404(db, tenant_id)
    data = body.model_dump(exclude_unset=True)
    if "nomina_enabled" in data and data["nomina_enabled"] is not None:
        tenant.nomina_enabled = bool(data["nomina_enabled"])
    if "payroll_quota" in data and data["payroll_quota"] is not None:
        try:
            assert_quota(db, tenant, int(data["payroll_quota"]))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        tenant.payroll_quota = int(data["payroll_quota"])
    if "payroll_mode" in data and data["payroll_mode"] is not None:
        mode = str(data["payroll_mode"]).strip().lower()
        if mode == "production" and not (tenant.nit_cda or "").strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Para producción el CDA debe tener NIT. Cárguelo en los datos del CDA.",
            )
        tenant.payroll_mode = mode
        _sync_closed_slips(db, tenant, mode)
    db.commit()
    db.refresh(tenant)
    return _tenant_out(db, tenant)
