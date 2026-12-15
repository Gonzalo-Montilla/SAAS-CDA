"""
Schemas de Usuario
"""
from pydantic import BaseModel, EmailStr, ConfigDict, Field
from datetime import datetime
from typing import Optional
from uuid import UUID


class TenantBrandingResponse(BaseModel):
    nombre_comercial: str
    logo_url: Optional[str] = None
    formato_prerevision_version: Optional[str] = None
    color_primario: str
    color_secundario: str


class TenantBillingInfoResponse(BaseModel):
    """Estado de acceso por suscripción demo / pago (modales en app tenant)."""

    gate: str = Field(description="ok | trial | soft | hard")
    subscription_status: str = ""
    plan_actual: Optional[str] = None
    plan_ends_at: Optional[datetime] = None
    demo_ends_at: Optional[datetime] = None
    soft_grace_ends_at: Optional[datetime] = None


class UsuarioBase(BaseModel):
    """Base de usuario"""
    email: EmailStr
    nombre_completo: str
    rol: str


class UsuarioCreate(BaseModel):
    """Crear usuario"""
    email: EmailStr
    password: str
    nombre_completo: str
    rol: str = "cajero"


class UsuarioUpdate(BaseModel):
    """Actualizar usuario"""
    email: Optional[EmailStr] = None
    nombre_completo: Optional[str] = None
    rol: Optional[str] = None
    activo: Optional[bool] = None


class SucursalBasica(BaseModel):
    id: UUID
    nombre: str
    codigo: Optional[str] = None
    activa: bool
    es_principal: bool

    model_config = ConfigDict(from_attributes=True)


class UsuarioResponse(BaseModel):
    """Respuesta de usuario"""
    id: UUID
    tenant_id: UUID
    # str (no EmailStr): emails legacy en BD pueden no pasar validación RFC y romper /auth/me con 500.
    email: str = Field(max_length=255)
    nombre_completo: str
    rol: str
    activo: bool
    created_at: datetime
    modulos_extra: list[str] = Field(
        default_factory=list,
        description="Módulos que este usuario abre además de los de su rol. Vacío = creación normal.",
    )
    tenant_slug: Optional[str] = None
    tenant_branding: Optional[TenantBrandingResponse] = None
    sucursal_id: Optional[UUID] = None
    sucursales: Optional[list[SucursalBasica]] = None
    active_sucursal_id: Optional[UUID] = None
    tenant_sedes_totales: Optional[int] = Field(
        default=None,
        description="Límite de sedes contratado en el plan del tenant (p. ej. registro inicial).",
    )
    tenant_billing: Optional[TenantBillingInfoResponse] = Field(
        default=None,
        description="Gate de facturación demo (modales) y fechas de gracia.",
    )
    tenant_nomina_enabled: bool = Field(
        default=False,
        description="Indica si el módulo de nómina está habilitado para el tenant.",
    )
    tenant_exogena_enabled: bool = Field(
        default=False,
        description="Indica si el módulo de exógena está habilitado para el tenant.",
    )
    tenant_sarlaft_enabled: bool = Field(
        default=False,
        description="Indica si el módulo SARLAFT está habilitado para el tenant.",
    )
    tenant_motocarro_enabled: bool = Field(
        default=False,
        description="Indica si el CDA inspecciona motocarros (alcance RTM).",
    )
    tenant_preventiva_sin_factus: bool = Field(
        default=False,
        description="Si es true, Caja cobra preventiva sin emitir factura electrónica (solo lectura; lo configura CDASoft).",
    )
    tenant_peritaje_enabled: bool = Field(
        default=False,
        description="Si es true, el CDA puede registrar peritaje (solo lectura; lo enciende CDASoft).",
    )
    tenant_descuento_caja_enabled: bool = Field(
        default=False,
        description="Si es true, Caja puede anotar un descuento en pesos al cobrar la RTM (solo lectura; lo enciende CDASoft).",
    )
    tenant_cuenta_principal_nombre: str = Field(
        default="Cuenta principal",
        description="Nombre del banco o cuenta principal del CDA (p. ej. Bancolombia, Davivienda).",
    )

    model_config = ConfigDict(from_attributes=True)


class UsuarioList(BaseModel):
    """Lista de usuarios"""
    usuarios: list[UsuarioResponse]
    total: int
