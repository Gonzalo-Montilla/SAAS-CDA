"""
API Router principal v1
"""
from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    tenant_billing,
    saas_auth,
    saas_payroll,
    onboarding,
    sucursales,
    vehiculos,
    cajas,
    tarifas,
    config,
    tesoreria,
    reportes,
    usuarios,
    notificaciones,
    support,
    quality,
    appointments,
    factus,
    whatsapp,
    documentos,
    proveedores_catalogo,
    dse_retencion_motor,
    payroll,
    runt_metricas,
    grok_metricas,
    campanas,
    sarlaft,
    exogena,
    obligaciones,
)

api_router = APIRouter()

# Incluir todos los routers de endpoints
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(tenant_billing.router, prefix="/tenant/billing", tags=["tenant-billing"])
api_router.include_router(saas_auth.router, prefix="/saas/auth", tags=["saas-auth"])
api_router.include_router(saas_payroll.router, prefix="/saas/auth", tags=["saas-payroll"])
api_router.include_router(onboarding.router, prefix="/onboarding", tags=["onboarding"])
api_router.include_router(sucursales.router, prefix="/sucursales", tags=["sucursales"])
api_router.include_router(vehiculos.router, prefix="/vehiculos", tags=["vehiculos"])
api_router.include_router(cajas.router, prefix="/cajas", tags=["cajas"])
api_router.include_router(tarifas.router, prefix="/tarifas", tags=["tarifas"])
api_router.include_router(tesoreria.router, prefix="/tesoreria", tags=["tesoreria"])
api_router.include_router(reportes.router, prefix="/reportes", tags=["reportes"])
api_router.include_router(usuarios.router, prefix="/usuarios", tags=["usuarios"])
api_router.include_router(config.router, prefix="/config", tags=["config"])
api_router.include_router(notificaciones.router, prefix="/notificaciones", tags=["notificaciones"])
api_router.include_router(support.router, prefix="/support", tags=["support"])
api_router.include_router(quality.router, prefix="/quality", tags=["quality"])
api_router.include_router(appointments.router, prefix="/appointments", tags=["appointments"])
api_router.include_router(factus.router, prefix="/factus", tags=["factus"])
api_router.include_router(whatsapp.router, prefix="/whatsapp", tags=["whatsapp"])
api_router.include_router(campanas.router, prefix="/campanas", tags=["campanas"])
api_router.include_router(documentos.router, prefix="/documentos", tags=["documentos"])
api_router.include_router(
    proveedores_catalogo.router, prefix="/proveedores-catalogo", tags=["proveedores-catalogo"]
)
api_router.include_router(
    dse_retencion_motor.router, prefix="/dse-retencion", tags=["dse-retencion"]
)
api_router.include_router(payroll.router, prefix="/payroll", tags=["payroll"])
api_router.include_router(sarlaft.router, prefix="/sarlaft", tags=["sarlaft"])
api_router.include_router(sarlaft.public_router, prefix="/sarlaft", tags=["sarlaft-public"])
api_router.include_router(runt_metricas.router, prefix="/runt-metricas", tags=["runt-metricas"])
api_router.include_router(grok_metricas.router, prefix="/grok-metricas", tags=["grok-metricas"])
api_router.include_router(exogena.router, prefix="/exogena", tags=["exogena"])
api_router.include_router(obligaciones.router, prefix="/obligaciones", tags=["obligaciones"])
