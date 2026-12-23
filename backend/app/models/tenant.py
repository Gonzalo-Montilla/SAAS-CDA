"""
Modelo de Tenant (organización CDA) para baseline SaaS multitenant.
"""
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
import uuid

from app.db.database import Base


class Tenant(Base):
    """Tenant/organización del SaaS."""
    __tablename__ = "tenants"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nombre = Column(String(200), nullable=False)
    slug = Column(String(120), unique=True, nullable=False, index=True)
    activo = Column(Boolean, default=True, nullable=False)
    nit_cda = Column(String(30), unique=True, nullable=True, index=True)
    correo_electronico = Column(String(255), nullable=True)
    nombre_representante = Column(String(200), nullable=True)
    celular = Column(String(30), nullable=True)
    nombre_comercial = Column(String(200), nullable=False, default="CDASOFT")
    logo_url = Column(String(500), nullable=True)
    logo_calidad_url = Column(String(500), nullable=True)
    formato_prerevision_version = Column(String(50), nullable=True)
    formato_prerevision_condiciones = Column(Text, nullable=True)
    formato_prerevision_politica_datos = Column(Text, nullable=True)
    pos_receipt_enabled = Column(Boolean, nullable=False, default=False)
    pos_receipt_width = Column(String(10), nullable=False, default="80mm")
    color_primario = Column(String(20), nullable=False, default="#2563eb")
    color_secundario = Column(String(20), nullable=False, default="#0f172a")
    plan_actual = Column(String(30), nullable=False, default="demo")
    subscription_status = Column(String(30), nullable=False, default="trial")
    sedes_totales = Column(Integer, nullable=False, default=1)
    plan_started_at = Column(DateTime, nullable=True)
    plan_ends_at = Column(DateTime, nullable=True)
    demo_ends_at = Column(DateTime, nullable=True)
    billing_cycle_days = Column(Integer, nullable=False, default=30)
    next_billing_at = Column(DateTime, nullable=True)
    last_payment_at = Column(DateTime, nullable=True)
    nomina_enabled = Column(Boolean, nullable=False, default=False)
    payroll_mode = Column(String(20), nullable=False, default="manual")
    payroll_documents = Column(Integer, nullable=False, default=0)
    payroll_quota = Column(Integer, nullable=False, default=0)
    payroll_used = Column(Integer, nullable=False, default=0)
    sarlaft_enabled = Column(Boolean, nullable=False, default=False)
    exogena_enabled = Column(Boolean, nullable=False, default=False)
    motocarro_enabled = Column(Boolean, nullable=False, default=False)
    preventiva_sin_factus = Column(Boolean, nullable=False, default=False)
    # Producto peritaje. Lo enciende CDASoft; el CDA no lo ve ni lo cambia.
    peritaje_enabled = Column(Boolean, nullable=False, default=False)
    # Descuento de mostrador en Caja. Lo enciende CDASoft; el CDA no lo ve ni lo cambia.
    descuento_caja_enabled = Column(Boolean, nullable=False, default=False)
    # Etiqueta de la cuenta bancaria principal (Bancolombia, Davivienda, etc.). Vacío = "Cuenta principal".
    cuenta_principal_nombre = Column(String(80), nullable=True)
    sarlaft_mode = Column(String(20), nullable=False, default="manual")
    # Cuota módulo Documentos (MB). NULL = default global; 0 = ilimitado; >0 = tope de este CDA.
    documentos_quota_mb = Column(Integer, nullable=True)

    # Facturación electrónica (Factus / DIAN): matriz / por defecto del CDA
    factus_municipality_id = Column(Integer, nullable=True)
    direccion_facturacion = Column(String(500), nullable=True)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    usuarios = relationship("Usuario", back_populates="tenant")

    def __repr__(self):
        return f"<Tenant {self.slug}>"
