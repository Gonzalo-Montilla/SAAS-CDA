"""
Libro de recaudo electrónico (bancos y billeteras).

Separado de caja fuerte (`movimientos_tesoreria`): el saldo de tesorería
no incluye estos asientos.
"""
from sqlalchemy import Column, String, Numeric, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
import uuid

from app.db.database import Base


CANALES_TRANSFERENCIA = ("nequi", "daviplata", "cuenta_principal")
ALIAS_CANAL_CUENTA_PRINCIPAL = frozenset({"cuenta_principal", "bancolombia"})
DESTINOS_RECAUDO = ("cuenta_principal", "nequi", "daviplata")
BILLETERAS_BARRIDO = ("nequi", "daviplata")
ORIGENES_COBRO = ("datafono_debito", "datafono_credito", "transferencia")
ORIGENES_RECAUDO = ORIGENES_COBRO + ("barrido", "comision_datafono", "tesoreria")
TIPOS_RECAUDO = ("ingreso", "egreso")


class MovimientoRecaudo(Base):
    """Asiento de recaudo hacia cuenta principal, Nequi o Daviplata."""

    __tablename__ = "movimientos_recaudo"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True, index=True)

    destino = Column(String(40), nullable=False)
    origen = Column(String(40), nullable=False)
    tipo = Column(String(20), nullable=False, default="ingreso")
    monto = Column(Numeric(12, 2), nullable=False)
    concepto = Column(Text, nullable=False)
    numero_comprobante = Column(String(50), nullable=True)
    grupo_id = Column(UUID(as_uuid=True), nullable=True, index=True)

    movimiento_caja_id = Column(
        UUID(as_uuid=True),
        ForeignKey("movimientos_caja.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    movimiento_tesoreria_id = Column(
        UUID(as_uuid=True),
        ForeignKey("movimientos_tesoreria.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    vehiculo_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vehiculos_proceso.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    caja_id = Column(UUID(as_uuid=True), ForeignKey("cajas.id", ondelete="SET NULL"), nullable=True)

    fecha_movimiento = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        nullable=False,
    )
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    created_by = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)

    anulado = Column(Boolean, nullable=False, default=False)
    motivo_anulacion = Column(Text, nullable=True)
    anulado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    fecha_anulacion = Column(DateTime, nullable=True)

    movimiento_caja = relationship("MovimientoCaja", foreign_keys=[movimiento_caja_id])
    vehiculo = relationship("VehiculoProceso", foreign_keys=[vehiculo_id])
    usuario = relationship("Usuario", foreign_keys=[created_by])

    def __repr__(self):
        return f"<MovimientoRecaudo {self.destino} {self.origen} ${self.monto}>"
