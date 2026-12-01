from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class PayrollEmployeeIn(BaseModel):
    document_type: str = Field(default="CC", pattern="^(CC|CE|PPT)$")
    document_number: str = Field(min_length=4, max_length=20)
    first_name: str = Field(min_length=1, max_length=80)
    other_names: str | None = Field(default=None, max_length=80)
    first_surname: str = Field(min_length=1, max_length=80)
    second_surname: str | None = Field(default=None, max_length=80)
    cargo: str | None = Field(default=None, max_length=120)
    contract_type: str = Field(default="indefinido", pattern="^(indefinido|fijo|obra|aprendizaje|practicas)$")
    entry_date: date
    exit_date: date | None = None
    salary: int = Field(ge=1, le=500_000_000)
    integral_salary: bool = False
    pay_period: str = Field(default="mes", pattern="^(mes|quincena)$")
    payment_method: str = Field(default="efectivo", pattern="^(efectivo|consignacion)$")
    bank_name: str | None = Field(default=None, max_length=80)
    account_type: str | None = Field(default=None, pattern="^(ahorros|corriente)$")
    account_number: str | None = Field(default=None, max_length=40)
    eps: str | None = Field(default=None, max_length=120)
    pension_fund: str | None = Field(default=None, max_length=120)
    arl: str | None = Field(default=None, max_length=120)
    compensation_fund: str | None = Field(default=None, max_length=120)
    risk_class: int = Field(default=1, ge=1, le=5)
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=250)
    emergency_name: str | None = Field(default=None, max_length=120)
    emergency_relation: str | None = Field(default=None, max_length=80)
    emergency_phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _payment_and_emergency(self):
        if self.payment_method == "consignacion":
            if not (self.bank_name and self.account_type and self.account_number):
                raise ValueError("En consignación hacen falta banco, tipo y número de cuenta.")
        if self.emergency_name or self.emergency_phone:
            if not (self.emergency_name and self.emergency_phone):
                raise ValueError("Si hay contacto de emergencia, hacen falta nombre y celular.")
        if self.exit_date and self.exit_date < self.entry_date:
            raise ValueError("La fecha de salida no puede ser anterior al ingreso.")
        return self


class PayrollEmployeeOut(PayrollEmployeeIn):
    id: UUID
    created_at: datetime

    class Config:
        from_attributes = True


class PayrollCedulaLookupOut(BaseModel):
    encontrado: bool
    document_number: str | None = None
    first_name: str | None = None
    other_names: str | None = None
    first_surname: str | None = None
    second_surname: str | None = None
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    cached: bool = False
    fuente: str = "coresoft_cedula"


class PayrollSlipPatch(BaseModel):
    days_worked: int | None = Field(default=None, ge=0, le=30)
    extra_diurna: Decimal | None = Field(default=None, ge=0, le=96)
    extra_nocturna: Decimal | None = Field(default=None, ge=0, le=96)
    extra_domingo: Decimal | None = Field(default=None, ge=0, le=96)
    incapacity_days: int | None = Field(default=None, ge=0, le=30)
    loan: int | None = Field(default=None, ge=0)
    libranza: int | None = Field(default=None, ge=0)


class PayrollSlipOut(BaseModel):
    id: UUID
    employee_id: UUID
    employee_name: str
    document_number: str
    document_type: str = "CC"
    cargo: str | None = None
    salary: int = 0
    integral_salary: bool = False
    pay_period: str
    days_worked: int
    days_touched: bool
    extra_diurna: Decimal
    extra_nocturna: Decimal
    extra_domingo: Decimal
    incapacity_days: int
    loan: int
    libranza: int
    sueldo: int
    auxilio: int
    extra_diurna_pago: int
    extra_nocturna_pago: int
    extra_domingo_pago: int
    incapacidad: int
    salud: int
    pension: int
    solidaridad: int
    solidaridad_pct: Decimal = Decimal("0")
    hora_ordinaria: int = 0
    devengado: int
    deducido: int
    neto: int
    primera_quincena: int
    segunda_quincena: int
    ibc: int
    pila_pension: int = 0
    pila_arl: int = 0
    pila_caja: int = 0
    pila_salud: int = 0
    pila_sena: int = 0
    pila_icbf: int = 0
    pila_total: int
    prima_causada: int = 0
    cesantias_causadas: int = 0
    intereses_causados: int = 0
    vacaciones_causadas: int = 0
    vacaciones_dias: Decimal = Decimal("0")
    prima_pagada: int = 0
    cesantias_pagadas: int = 0
    intereses_pagados: int = 0
    vacaciones_pagadas: int = 0
    vacaciones_pagadas_dias: int | None = None
    status: str
    pending_adjust: bool
    adjust_kind: str | None = None
    cune: str | None = None
    dian_note: str | None = None
    emision_id: str | None = None
    sequence_code: str | None = None
    issued_ambiente: int | None = None
    cune_qr_url: str | None = None
    cune_qr_svg: str | None = None

    class Config:
        from_attributes = True


class PayrollRunOut(BaseModel):
    id: UUID
    year: int
    month: int
    status: str
    payroll_mode: str
    payroll_quota: int = 0
    payroll_used: int = 0
    payroll_remaining: int = 0
    can_send_dian: bool = False
    tenant_name: str = ""
    tenant_nit: str | None = None
    slips: list[PayrollSlipOut]
    pila_amount: int
    pila_pension: int = 0
    pila_arl: int = 0
    pila_caja: int = 0
    pila_salud: int = 0
    pila_sena: int = 0
    pila_icbf: int = 0
    exonerado_parafiscales: bool
    people_count: int
    neto_total: int
    devengado_total: int = 0
    deducido_total: int = 0
    primera_total: int = 0
    segunda_total: int = 0
    prima_amount: int = 0
    cesantias_amount: int = 0
    intereses_amount: int = 0
    vacaciones_amount: int = 0
    vacaciones_days: Decimal = Decimal("0")
    smmlv: int = 0
    auxilio_transporte: int = 0
    hours_in_month: int = 0
    sunday_factor: Decimal = Decimal("0")
    paid_at: datetime | None = None
    paid_from: str | None = None
    first_paid_at: datetime | None = None
    first_paid_from: str | None = None
    second_paid_at: datetime | None = None
    second_paid_from: str | None = None
    pila_paid_at: datetime | None = None
    pila_paid_from: str | None = None
    prima_pagada: bool = False
    cesantias_pagadas: bool = False
    intereses_pagados: bool = False
    prima_a_pagar: int = 0
    cesantias_a_pagar: int = 0
    intereses_a_pagar: int = 0
    cesantias_anio: int | None = None
    intereses_anio: int | None = None

    class Config:
        from_attributes = True


class PayrollAdjustIn(BaseModel):
    kind: str = Field(pattern="^(reemplazar|eliminar)$")


class PayrollModeIn(BaseModel):
    mode: str = Field(pattern="^(manual|test)$")


class PayrollPayIn(BaseModel):
    kind: str = Field(pattern="^(mes|primera|segunda|pila|prima|cesantias|intereses|vacaciones)$")
    paid_from: str = Field(pattern="^(cuenta_principal|nequi|daviplata)$")
    employee_id: UUID | None = None
    vacaciones_days: int | None = Field(default=None, ge=1, le=30)
    vacaciones_start: date | None = None
    vacaciones_end: date | None = None
