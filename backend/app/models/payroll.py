from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.database import Base


class PayrollEmployee(Base):
    __tablename__ = "payroll_employees"
    __table_args__ = (UniqueConstraint("tenant_id", "document_number", name="ux_payroll_employee_doc"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    document_type = Column(String(8), nullable=False, default="CC")
    document_number = Column(String(20), nullable=False)
    first_name = Column(String(80), nullable=False)
    other_names = Column(String(80), nullable=True)
    first_surname = Column(String(80), nullable=False)
    second_surname = Column(String(80), nullable=True)
    cargo = Column(String(120), nullable=True)
    contract_type = Column(String(20), nullable=False, default="indefinido")
    entry_date = Column(Date, nullable=False)
    exit_date = Column(Date, nullable=True)
    salary = Column(Integer, nullable=False)
    integral_salary = Column(Boolean, nullable=False, default=False)
    pay_period = Column(String(12), nullable=False, default="mes")
    payment_method = Column(String(16), nullable=False, default="efectivo")
    bank_name = Column(String(80), nullable=True)
    account_type = Column(String(16), nullable=True)
    account_number = Column(String(40), nullable=True)
    eps = Column(String(120), nullable=True)
    pension_fund = Column(String(120), nullable=True)
    arl = Column(String(120), nullable=True)
    compensation_fund = Column(String(120), nullable=True)
    risk_class = Column(Integer, nullable=False, default=1)
    phone = Column(String(30), nullable=True)
    address = Column(String(250), nullable=True)
    emergency_name = Column(String(120), nullable=True)
    emergency_relation = Column(String(80), nullable=True)
    emergency_phone = Column(String(30), nullable=True)
    email = Column(String(255), nullable=True)
    contract_relpath = Column(String(512), nullable=True)
    contract_filename = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    slips = relationship("PayrollSlip", back_populates="employee")


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("tenant_id", "year", "month", name="ux_payroll_run_month"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    status = Column(String(16), nullable=False, default="abierta")
    paid_at = Column(DateTime, nullable=True)
    paid_from = Column(String(120), nullable=True)
    first_paid_at = Column(DateTime, nullable=True)
    first_paid_from = Column(String(120), nullable=True)
    second_paid_at = Column(DateTime, nullable=True)
    second_paid_from = Column(String(120), nullable=True)
    pila_paid_at = Column(DateTime, nullable=True)
    pila_paid_from = Column(String(120), nullable=True)
    pila_amount = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    slips = relationship("PayrollSlip", back_populates="run", cascade="all, delete-orphan")


class PayrollSlip(Base):
    __tablename__ = "payroll_slips"
    __table_args__ = (UniqueConstraint("run_id", "employee_id", name="ux_payroll_slip_run_employee"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    run_id = Column(UUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(
        UUID(as_uuid=True), ForeignKey("payroll_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    days_worked = Column(Integer, nullable=False, default=30)
    days_touched = Column(Boolean, nullable=False, default=False)
    extra_diurna = Column(Numeric(8, 2), nullable=False, default=Decimal("0"))
    extra_nocturna = Column(Numeric(8, 2), nullable=False, default=Decimal("0"))
    extra_domingo = Column(Numeric(8, 2), nullable=False, default=Decimal("0"))
    incapacity_days = Column(Integer, nullable=False, default=0)
    loan = Column(Integer, nullable=False, default=0)
    libranza = Column(Integer, nullable=False, default=0)
    sueldo = Column(Integer, nullable=False, default=0)
    auxilio = Column(Integer, nullable=False, default=0)
    extra_diurna_pago = Column(Integer, nullable=False, default=0)
    extra_nocturna_pago = Column(Integer, nullable=False, default=0)
    extra_domingo_pago = Column(Integer, nullable=False, default=0)
    incapacidad = Column(Integer, nullable=False, default=0)
    salud = Column(Integer, nullable=False, default=0)
    pension = Column(Integer, nullable=False, default=0)
    solidaridad = Column(Integer, nullable=False, default=0)
    solidaridad_pct = Column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    devengado = Column(Integer, nullable=False, default=0)
    deducido = Column(Integer, nullable=False, default=0)
    neto = Column(Integer, nullable=False, default=0)
    primera_quincena = Column(Integer, nullable=False, default=0)
    segunda_quincena = Column(Integer, nullable=False, default=0)
    ibc = Column(Integer, nullable=False, default=0)
    pila_total = Column(Integer, nullable=False, default=0)
    prima_days = Column(Integer, nullable=True)
    prima_amount = Column(Integer, nullable=False, default=0)
    intereses_amount = Column(Integer, nullable=False, default=0)
    cesantias_amount = Column(Integer, nullable=False, default=0)
    vacaciones_days = Column(Integer, nullable=True)
    vacaciones_amount = Column(Integer, nullable=False, default=0)
    vacaciones_start = Column(Date, nullable=True)
    vacaciones_end = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="por_revisar")
    emision_id = Column(String(80), nullable=True)
    sequence_code = Column(String(12), nullable=True)
    cune = Column(String(120), nullable=True)
    dian_note = Column(String(400), nullable=True)
    issued_on = Column(Date, nullable=True)
    issued_time = Column(String(20), nullable=True)
    issued_ambiente = Column(Integer, nullable=True)
    issued_xml = Column(String(3), nullable=True)
    dian_snapshot = Column(Text, nullable=True)
    accepted_accrued = Column(Integer, nullable=True)
    accepted_deducted = Column(Integer, nullable=True)
    accepted_net = Column(Integer, nullable=True)
    prior_cune = Column(String(120), nullable=True)
    prior_sequence = Column(String(12), nullable=True)
    prior_emision = Column(String(80), nullable=True)
    prior_issued_on = Column(Date, nullable=True)
    prior_issued_time = Column(String(20), nullable=True)
    prior_ambiente = Column(Integer, nullable=True)
    adjust_kind = Column(String(16), nullable=True)
    pending_adjust = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    run = relationship("PayrollRun", back_populates="slips")
    employee = relationship("PayrollEmployee", back_populates="slips")


class PayrollProvision(Base):
    __tablename__ = "payroll_provisions"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "period_key", name="ux_payroll_provision"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)
    period_key = Column(String(80), nullable=False)
    amount = Column(Integer, nullable=False, default=0)
    paid_at = Column(DateTime, nullable=True)
    paid_from = Column(String(120), nullable=True)
    tesoreria_id = Column(UUID(as_uuid=True), ForeignKey("movimientos_tesoreria.id"), nullable=True)
    run_id = Column(UUID(as_uuid=True), ForeignKey("payroll_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id = Column(
        UUID(as_uuid=True), ForeignKey("payroll_employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class PayrollPool(Base):
    __tablename__ = "payroll_pools"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    total_documents = Column(Integer, nullable=False, default=0)
    expires_on = Column(Date, nullable=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
