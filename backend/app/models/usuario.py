"""
Modelo de Usuario
"""
from sqlalchemy import Column, String, Boolean, DateTime, Enum as SQLEnum, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
import uuid
import enum

from app.db.database import Base


class RolEnum(str, enum.Enum):
    """Roles de usuario"""
    GERENTE = "gerente"
    ADMINISTRADOR = "administrador"
    OFICIAL_CUMPLIMIENTO = "oficial_cumplimiento"
    CAJERO = "cajero"
    RECEPCIONISTA = "recepcionista"
    CONTADOR = "contador"
    COMERCIAL = "comercial"
    INSPECTOR = "inspector"


class Usuario(Base):
    """Usuario del sistema"""
    __tablename__ = "usuarios"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id"), nullable=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    nombre_completo = Column(String(200), nullable=False)
    rol = Column(SQLEnum(RolEnum), nullable=False, default=RolEnum.CAJERO)
    activo = Column(Boolean, default=True, nullable=False)
    pos_auto_print_prompt = Column(Boolean, default=True, nullable=False)
    
    # Auditoría
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relaciones
    tenant = relationship("Tenant", back_populates="usuarios")
    sucursal = relationship("Sucursal", foreign_keys=[sucursal_id])
    sucursales_asignadas = relationship(
        "UsuarioSucursal",
        back_populates="usuario",
        cascade="all, delete-orphan",
    )
    reset_tokens = relationship("PasswordResetToken", back_populates="usuario", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Usuario {self.email} - {self.rol}>"


class UsuarioSucursal(Base):
    """Sedes en las que un usuario puede operar (cajero, recepción, admin de sede)."""
    __tablename__ = "usuario_sucursales"
    __table_args__ = (UniqueConstraint("usuario_id", "sucursal_id", name="ux_usuario_sucursal"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    sucursal_id = Column(UUID(as_uuid=True), ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    usuario = relationship("Usuario", back_populates="sucursales_asignadas")
    sucursal = relationship("Sucursal")


class UsuarioModuloExtra(Base):
    """Módulo que el usuario abre además de lo que ya trae su rol."""
    __tablename__ = "usuario_modulos_extra"
    __table_args__ = (UniqueConstraint("usuario_id", "modulo", name="ux_usuario_modulo_extra"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    modulo = Column(String(32), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
