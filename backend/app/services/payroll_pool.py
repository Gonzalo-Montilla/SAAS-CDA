"""Bolsa de documentos de nómina electrónica (e-Misión) y cupo por CDA."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.payroll import PayrollPool
from app.models.tenant import Tenant


def get_or_create_pool(db: Session) -> PayrollPool:
    row = db.query(PayrollPool).order_by(PayrollPool.id.asc()).first()
    if row is None:
        row = PayrollPool(total_documents=0)
        db.add(row)
        db.flush()
    return row


def assigned_total(db: Session, *, exclude_tenant_id=None) -> int:
    q = db.query(func.coalesce(func.sum(Tenant.payroll_quota), 0))
    if exclude_tenant_id is not None:
        q = q.filter(Tenant.id != exclude_tenant_id)
    return int(q.scalar() or 0)


def used_total(db: Session) -> int:
    return int(db.query(func.coalesce(func.sum(Tenant.payroll_used), 0)).scalar() or 0)


def _tenant_mode(tenant: Tenant) -> str:
    value = (getattr(tenant, "payroll_mode", None) or "manual").strip().lower()
    return value if value in {"manual", "test", "production"} else "manual"


def tenants_breakdown(db: Session) -> list[dict]:
    rows = db.query(Tenant).order_by(Tenant.nombre_comercial.asc(), Tenant.nombre.asc()).all()
    out = []
    for tenant in rows:
        quota = int(getattr(tenant, "payroll_quota", 0) or 0)
        used = int(getattr(tenant, "payroll_used", 0) or 0)
        enabled = bool(getattr(tenant, "nomina_enabled", False))
        mode = _tenant_mode(tenant)
        if not enabled and quota <= 0 and used <= 0 and mode == "manual":
            continue
        out.append(
            {
                "tenant_id": str(tenant.id),
                "slug": tenant.slug,
                "nombre": tenant.nombre_comercial or tenant.nombre,
                "nomina_enabled": enabled,
                "payroll_mode": mode,
                "payroll_quota": quota,
                "payroll_used": used,
                "payroll_remaining": max(0, quota - used),
            }
        )
    return out


def snapshot(db: Session, *, with_tenants: bool = False) -> dict:
    pool = get_or_create_pool(db)
    assigned = assigned_total(db)
    used = used_total(db)
    total = int(pool.total_documents or 0)
    return {
        "total_documents": total,
        "expires_on": pool.expires_on,
        "assigned": assigned,
        "used": used,
        "available": max(0, total - assigned),
        "remaining_in_pool": max(0, total - used),
        "by_tenant": tenants_breakdown(db) if with_tenants else [],
    }


def assert_quota(db: Session, tenant: Tenant, new_quota: int) -> None:
    if new_quota < int(tenant.payroll_used or 0):
        raise ValueError("No puede dejar el cupo por debajo de los documentos ya usados.")
    pool = snapshot(db)
    others = assigned_total(db, exclude_tenant_id=tenant.id)
    if others + new_quota > pool["total_documents"]:
        raise ValueError(
            f"La bolsa tiene {pool['total_documents']} documentos y ya hay {others} asignados a otros CDA. "
            f"Quedan {max(0, pool['total_documents'] - others)} para este CDA."
        )


def reserve_production_doc(tenant: Tenant) -> None:
    quota = int(tenant.payroll_quota or 0)
    used = int(tenant.payroll_used or 0)
    if quota <= 0 or used >= quota:
        raise ValueError("Este CDA no tiene documentos de nómina electrónica disponibles.")
    tenant.payroll_used = used + 1


def release_production_doc(tenant: Tenant) -> None:
    used = int(tenant.payroll_used or 0)
    if used > 0:
        tenant.payroll_used = used - 1
