from types import SimpleNamespace
from unittest.mock import MagicMock

from app.services.payroll_pool import (
    release_production_doc,
    reserve_production_doc,
    tenants_breakdown,
)


def test_reserve_production_doc_until_quota():
    tenant = SimpleNamespace(payroll_quota=2, payroll_used=0)
    reserve_production_doc(tenant)
    assert tenant.payroll_used == 1
    reserve_production_doc(tenant)
    assert tenant.payroll_used == 2
    try:
        reserve_production_doc(tenant)
    except ValueError as exc:
        assert "disponibles" in str(exc).lower()
    else:
        raise AssertionError("debía rechazar sin cupo")


def test_release_production_doc():
    tenant = SimpleNamespace(payroll_quota=3, payroll_used=1)
    release_production_doc(tenant)
    assert tenant.payroll_used == 0
    release_production_doc(tenant)
    assert tenant.payroll_used == 0


def test_zero_quota_cannot_send():
    tenant = SimpleNamespace(payroll_quota=0, payroll_used=0)
    try:
        reserve_production_doc(tenant)
    except ValueError:
        return
    raise AssertionError("debía rechazar cupo 0")


def test_tenants_breakdown_skips_idle():
    idle = SimpleNamespace(
        id="1",
        slug="idle",
        nombre_comercial="Idle",
        nombre="Idle",
        payroll_quota=0,
        payroll_used=0,
        nomina_enabled=False,
        payroll_mode="manual",
    )
    active = SimpleNamespace(
        id="2",
        slug="cda",
        nombre_comercial="CDA Uno",
        nombre="CDA Uno",
        payroll_quota=100,
        payroll_used=3,
        nomina_enabled=True,
        payroll_mode="production",
    )
    db = MagicMock()
    db.query.return_value.order_by.return_value.all.return_value = [idle, active]
    rows = tenants_breakdown(db)
    assert len(rows) == 1
    assert rows[0]["slug"] == "cda"
    assert rows[0]["payroll_remaining"] == 97
