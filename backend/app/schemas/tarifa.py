"""
Schemas de Tarifas
"""
from pydantic import BaseModel, Field, ConfigDict, model_validator
from decimal import Decimal
from datetime import date
from typing import Optional
from uuid import UUID


class TarifaCreate(BaseModel):
    """Crear tarifa"""
    ano_vigencia: int = Field(ge=2020, le=2050)
    vigencia_inicio: date
    vigencia_fin: date
    tipo_vehiculo: str = Field(pattern="^(moto|liviano_particular|liviano_publico|pesado_particular|pesado_publico|motocarro_particular|motocarro_publico|pruebas_auditoria)$")
    antiguedad_min: int = Field(ge=0)
    antiguedad_max: Optional[int] = None
    sucursal_id: Optional[UUID] = None
    valor_rtm: Decimal = Field(ge=0)
    valor_terceros_runt: Decimal = Field(ge=0)
    valor_terceros_sicov: Decimal = Field(ge=0)
    valor_terceros_bancarizacion: Decimal = Field(ge=0)
    valor_terceros_ansv: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def validate_values(self):
        suma_terceros = (
            Decimal(str(self.valor_terceros_runt or 0))
            + Decimal(str(self.valor_terceros_sicov or 0))
            + Decimal(str(self.valor_terceros_bancarizacion or 0))
            + Decimal(str(self.valor_terceros_ansv or 0))
        )
        if self.tipo_vehiculo == "pruebas_auditoria":
            if Decimal(str(self.valor_rtm or 0)) != 0 or suma_terceros != 0:
                raise ValueError("Para 'pruebas_auditoria' el valor RTM y terceros deben ser exactamente 0.")
        else:
            if Decimal(str(self.valor_rtm or 0)) <= 0 or suma_terceros <= 0:
                raise ValueError("El valor RTM y la suma de terceros deben ser mayores a cero.")
        return self


class TarifaUpdate(BaseModel):
    """Actualizar tarifa.

    El año, las fechas y la antigüedad se pueden corregir en una tarifa ya creada.
    antiguedad_max en null significa «sin tope». Si el campo no viene, se deja como está.
    """
    valor_rtm: Optional[Decimal] = Field(default=None, ge=0)
    valor_terceros_runt: Optional[Decimal] = Field(default=None, ge=0)
    valor_terceros_sicov: Optional[Decimal] = Field(default=None, ge=0)
    valor_terceros_bancarizacion: Optional[Decimal] = Field(default=None, ge=0)
    valor_terceros_ansv: Optional[Decimal] = Field(default=None, ge=0)
    activa: Optional[bool] = None
    ano_vigencia: Optional[int] = Field(default=None, ge=1980, le=2050)
    vigencia_inicio: Optional[date] = None
    vigencia_fin: Optional[date] = None
    antiguedad_min: Optional[int] = Field(default=None, ge=0)
    antiguedad_max: Optional[int] = Field(default=None, ge=0)


class TarifaResponse(BaseModel):
    """Respuesta de tarifa"""
    id: UUID
    ano_vigencia: int
    vigencia_inicio: date
    vigencia_fin: date
    tipo_vehiculo: str
    sucursal_id: Optional[UUID] = None
    antiguedad_min: int
    antiguedad_max: Optional[int]
    valor_rtm: Decimal
    valor_terceros: Decimal
    valor_terceros_runt: Decimal
    valor_terceros_sicov: Decimal
    valor_terceros_bancarizacion: Decimal
    valor_terceros_ansv: Decimal
    valor_total: Decimal
    activa: bool
    descripcion_antiguedad: str
    
    model_config = ConfigDict(from_attributes=True)


class TarifasPorAno(BaseModel):
    """Tarifas agrupadas por año"""
    ano: int
    tarifas: list[TarifaResponse]


class ComisionSOATCreate(BaseModel):
    """Crear comisión SOAT"""
    tipo_vehiculo: str = Field(pattern="^(moto|carro)$")
    sucursal_id: Optional[UUID] = None
    valor_comision: Decimal = Field(gt=0)
    vigencia_inicio: date
    vigencia_fin: Optional[date] = None


class ComisionSOATUpdate(BaseModel):
    """Actualizar comisión SOAT"""
    tipo_vehiculo: Optional[str] = Field(default=None, pattern="^(moto|carro)$")
    valor_comision: Optional[Decimal] = Field(default=None, gt=0)
    vigencia_inicio: Optional[date] = None
    vigencia_fin: Optional[date] = None
    activa: Optional[bool] = None


class ComisionSOATResponse(BaseModel):
    """Respuesta de comisión SOAT"""
    id: UUID
    tipo_vehiculo: str
    sucursal_id: Optional[UUID] = None
    valor_comision: Decimal
    vigencia_inicio: date
    vigencia_fin: Optional[date]
    activa: bool
    
    model_config = ConfigDict(from_attributes=True)


class CalculoTarifa(BaseModel):
    """Resultado de cálculo de tarifa"""
    ano_modelo: int
    antiguedad: int
    tarifa_aplicable: TarifaResponse
    comision_soat: Optional[Decimal] = None
    total: Decimal
