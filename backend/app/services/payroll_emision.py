"""Arma el JSON 102 de e-Misión. No liquida ni habla HTTP."""
from __future__ import annotations

import calendar
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.models.payroll import PayrollEmployee, PayrollSlip
from app.models.tenant import Tenant
from app.services.payroll_math import sunday_factor
from app.utils.factus_validators import digito_verificacion_nit_colombia, solo_digitos

BOGOTA = ZoneInfo("America/Bogota")
DEFAULT_MUNICIPIO = "11001"
# DIVIPOLA DANE (2 dígitos). El id de municipio de Factus no es este código.
_DIVIPOLA_DEPT = frozenset(
    {
        "05",
        "08",
        "11",
        "13",
        "15",
        "17",
        "18",
        "19",
        "20",
        "23",
        "25",
        "27",
        "41",
        "44",
        "47",
        "50",
        "52",
        "54",
        "63",
        "66",
        "68",
        "70",
        "73",
        "76",
        "81",
        "85",
        "86",
        "88",
        "91",
        "94",
        "95",
        "97",
        "99",
    }
)

DOC_DIAN = {"CC": "13", "CE": "22", "PPT": "47"}
CONTRATO_DIAN = {
    "fijo": "1",
    "indefinido": "2",
    "obra": "3",
    "aprendizaje": "4",
    "practicas": "5",
}


def money2(value: int | float | Decimal | None) -> float:
    return float(Decimal(str(int(value or 0))))


def hours2(value) -> float:
    return float(Decimal(str(value or 0)).quantize(Decimal("0.01")))


def nit_digits(raw: str | None) -> str:
    return solo_digitos(raw or "")


def build_102(
    *,
    tenant: Tenant,
    emp: PayrollEmployee,
    slip: PayrollSlip,
    year: int,
    month: int,
    consecutive: int,
    mode: str,
) -> dict:
    return {"type": "102", "payroll": _payroll_body(
        tenant=tenant,
        emp=emp,
        slip=slip,
        year=year,
        month=month,
        consecutive=consecutive,
        mode=mode,
        xml_type="102",
    )}


_DELETE_OMIT = (
    "periodo",
    "trabajador",
    "pago",
    "fechas_pago",
    "devengados",
    "deducciones",
    "devengados_total",
    "deducciones_total",
    "comprobante_total",
)


def build_103(
    *,
    tenant: Tenant,
    emp: PayrollEmployee,
    slip: PayrollSlip,
    year: int,
    month: int,
    consecutive: int,
    mode: str,
    kind: str,
    predecessor: dict,
) -> dict:
    """Nota de ajuste. kind: reemplazar (1) o eliminar (2). El documento nuevo es tipo 103."""
    kind_n = (kind or "").strip().lower()
    if kind_n not in {"reemplazar", "eliminar"}:
        raise ValueError("La nota de ajuste reemplaza o elimina el documento autorizado.")
    if not predecessor.get("cune"):
        raise ValueError("La nota de ajuste necesita el código DIAN del documento que corrige.")
    body = _payroll_body(
        tenant=tenant,
        emp=emp,
        slip=slip,
        year=year,
        month=month,
        consecutive=consecutive,
        mode=mode,
        xml_type="103",
    )
    if kind_n == "eliminar":
        for key in _DELETE_OMIT:
            body.pop(key, None)
    secuencia = body.get("numero_secuencia_xml")
    if isinstance(secuencia, dict):
        secuencia.pop("codigo_trabajador", None)
    body["predecesor"] = predecessor
    return {
        "type": "103",
        "payroll": {
            "tipo_nota": 1 if kind_n == "reemplazar" else 2,
            "ajuste": body,
        },
    }


def _payroll_body(
    *,
    tenant: Tenant,
    emp: PayrollEmployee,
    slip: PayrollSlip,
    year: int,
    month: int,
    consecutive: int,
    mode: str,
    xml_type: str,
) -> dict:
    mode_n = (mode or "manual").strip().lower()
    if mode_n not in {"test", "production"}:
        raise ValueError("El mes se manda a la DIAN en modo de pruebas o producción, no en modo manual.")
    software_id = (settings.EMISION_SOFTWARE_ID or "").strip()
    software_pin = (settings.EMISION_SOFTWARE_PIN or "").strip()
    if not software_id or not software_pin:
        raise ValueError("Faltan software_id y software_pin de e-Misión en el servidor.")

    now = datetime.now(BOGOTA)
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    prefix = (settings.EMISION_PREFIX or "NDX").strip() or "NDX"
    consecutivo = f"{int(consecutive):06d}"
    municipio = _municipio(tenant, mode_n)
    direccion = (emp.address or tenant.direccion_facturacion or "Prueba").strip() or "Prueba"
    ambiente = 2 if mode_n == "test" else 1

    if mode_n == "test":
        emp_nit = nit_digits(settings.EMISION_TEST_EMPLOYER_NIT) or "901285179"
        emp_dv = (settings.EMISION_TEST_EMPLOYER_DV or "0").strip() or "0"
        emp_razon = (tenant.nombre_comercial or tenant.nombre or "Pruebas SAS").strip() or "Pruebas SAS"
    else:
        emp_nit = nit_digits(tenant.nit_cda)
        if len(emp_nit) < 5:
            raise ValueError("El CDA no tiene NIT para emitir nómina en producción.")
        emp_dv = str(digito_verificacion_nit_colombia(emp_nit))
        emp_razon = (tenant.nombre_comercial or tenant.nombre or "").strip() or "CDA"

    worked = (end - emp.entry_date).days + 1 if emp.entry_date <= end else 1
    if worked < 1:
        worked = 1

    pago = {"forma": "1", "metodo": "10"}
    if (emp.payment_method or "") == "consignacion":
        pago = {
            "forma": "1",
            "metodo": "42",
            "banco": (emp.bank_name or "").strip() or "Banco",
            "tipo_cuenta": "Ahorros" if (emp.account_type or "ahorros") == "ahorros" else "Corriente",
            "numero_cuenta": (emp.account_number or "").strip() or "0",
        }

    if emp.pay_period == "quincena":
        mid = date(year, month, 15)
        fechas = [mid.isoformat(), end.isoformat()]
    else:
        fechas = [end.isoformat()]

    devengados: dict = {
        "dias_trabajados": int(slip.days_worked or 0),
        "sueldo_trabajado": money2(slip.sueldo),
    }
    if int(slip.auxilio or 0) > 0:
        # e-Misión pide un arreglo. Un objeto suelto no lo escribe en el XML
        # y el total queda por encima de los conceptos.
        devengados["transporte"] = [
            {"auxilio": money2(slip.auxilio), "aloj_s": 0, "aloj_ns": 0}
        ]
    he_d = hours2(slip.extra_diurna)
    he_n = hours2(slip.extra_nocturna)
    he_s = hours2(slip.extra_domingo)
    sunday_pct = int((sunday_factor(year, month) - Decimal("1")) * Decimal("100"))
    if he_d > 0 and int(slip.extra_diurna_pago or 0) > 0:
        devengados["heds"] = [{"cantidad": he_d, "porcentaje": 25, "pago": money2(slip.extra_diurna_pago)}]
    if he_n > 0 and int(slip.extra_nocturna_pago or 0) > 0:
        devengados["hens"] = [{"cantidad": he_n, "porcentaje": 75, "pago": money2(slip.extra_nocturna_pago)}]
    if he_s > 0 and int(slip.extra_domingo_pago or 0) > 0:
        devengados["heddfs"] = [
            {"cantidad": he_s, "porcentaje": sunday_pct, "pago": money2(slip.extra_domingo_pago)}
        ]
    if int(slip.incapacidad or 0) > 0:
        devengados["incapacidad"] = money2(slip.incapacidad)
    if int(slip.prima_amount or 0) > 0:
        devengados["primas"] = [{"pago": money2(slip.prima_amount)}]
    if int(slip.cesantias_amount or 0) > 0:
        devengados["cesantias"] = money2(slip.cesantias_amount)
    if int(slip.intereses_amount or 0) > 0:
        devengados["intereses"] = money2(slip.intereses_amount)
    if int(slip.vacaciones_amount or 0) > 0:
        vac: dict = {"pago": money2(slip.vacaciones_amount)}
        if slip.vacaciones_days:
            vac["cantidad"] = int(slip.vacaciones_days)
        if slip.vacaciones_start:
            vac["fecha_inicio"] = slip.vacaciones_start.isoformat()
        if slip.vacaciones_end:
            vac["fecha_fin"] = slip.vacaciones_end.isoformat()
        devengados["vacaciones"] = vac

    deducciones: dict = {
        "salud": {"porcentaje": 4, "deduccion": money2(slip.salud)},
        "fondo_pension": {"porcentaje": 4, "deduccion": money2(slip.pension)},
    }
    fsp = int(slip.solidaridad or 0)
    if fsp > 0:
        pct = Decimal(str(slip.solidaridad_pct or 0))
        if pct <= 1:
            pct = pct * Decimal("100")
        deducciones["fondo_sp"] = {
            "porcentaje": float(pct),
            "deduccion": money2(fsp),
        }
    if int(slip.libranza or 0) > 0:
        deducciones["libranzas"] = [{"descripcion": "Libranza", "deduccion": money2(slip.libranza)}]
    if int(slip.loan or 0) > 0:
        deducciones["otras_deducciones"] = money2(slip.loan)

    hora = now.strftime("%H:%M:%S")
    payroll = {
            "periodo": {
                "fecha_ingreso": emp.entry_date.isoformat(),
                "fecha_liquidacion_inicio": start.isoformat(),
                "fecha_liquidacion_fin": end.isoformat(),
                "tiempo_laborado": worked,
                "fecha_gen": now.date().isoformat(),
            },
            "numero_secuencia_xml": {
                "codigo_trabajador": 0,
                "prefijo": prefix,
                "consecutivo": consecutivo,
            },
            "lugar_generacion_xml": {
                "pais": "CO",
                "municipio": municipio,
                "idioma": "es",
            },
            "proveedor_xml": {
                "razon_social": (settings.EMISION_PROVEEDOR_RAZON or "Nodexum SAS").strip(),
                "nit": nit_digits(settings.EMISION_PROVEEDOR_NIT) or "901285179",
                "dv": (settings.EMISION_PROVEEDOR_DV or "0").strip() or "0",
                "software_id": software_id,
                "software_pin": software_pin,
            },
            "informacion_general": {
                "ambiente": ambiente,
                "tipo_xml": xml_type,
                "fecha_gen": now.date().isoformat(),
                "hora_gen": hora,
                "periodo_nomina": 5,
                "tipo_moneda": "COP",
            },
            "empleador": {
                "razon_social": emp_razon,
                "nit": emp_nit,
                "dv": emp_dv,
                "pais": "CO",
                "municipio": municipio,
                "direccion": (tenant.direccion_facturacion or direccion or "Prueba").strip() or "Prueba",
            },
            "trabajador": {
                "tipo_trabajador": "01",
                "subtipo_trabajador": "01",
                "alto_riesgo": int(emp.risk_class or 1) >= 4,
                "tipo_documento": DOC_DIAN.get((emp.document_type or "CC").upper(), "13"),
                "numero_documento": (emp.document_number or "").strip(),
                "primer_apellido": (emp.first_surname or "").strip().upper(),
                "segundo_apellido": (emp.second_surname or "").strip().upper() or None,
                "primer_nombre": (emp.first_name or "").strip().upper(),
                "otros_nombres": (emp.other_names or "").strip().upper() or None,
                "pais_trabajo": "CO",
                "municipio_trabajo": municipio,
                "direccion_trabajo": direccion,
                "salario_integral": bool(emp.integral_salary),
                "tipo_contrato": CONTRATO_DIAN.get(emp.contract_type or "indefinido", "2"),
                "sueldo": money2(emp.salary),
                "codigo_trabajador": 0,
            },
            "pago": pago,
            "fechas_pago": fechas,
            "devengados": devengados,
            "deducciones": deducciones,
            "devengados_total": money2(slip.devengado),
            "deducciones_total": money2(slip.deducido),
            "comprobante_total": money2(slip.neto),
    }
    trab = payroll.get("trabajador")
    if isinstance(trab, dict):
        if not trab.get("segundo_apellido"):
            trab.pop("segundo_apellido", None)
        if not trab.get("otros_nombres"):
            trab.pop("otros_nombres", None)
    return payroll


def employer_nit_for(tenant: Tenant, mode: str) -> str:
    if (mode or "").strip().lower() == "test":
        return nit_digits(settings.EMISION_TEST_EMPLOYER_NIT) or "901285179"
    return nit_digits(tenant.nit_cda)


def _looks_divipola(code: str) -> bool:
    return len(code) == 5 and code.isdigit() and code[:2] in _DIVIPOLA_DEPT


def _municipio(tenant: Tenant, mode: str | None = None) -> str:
    """Código DIVIPOLA de 5 dígitos del catálogo e-Misión. No usar el id interno de Factus.

    En habilitación el empleador es Nodexum: va Bogotá (11001), como el JSON de ejemplo del PT.
    """
    if (mode or "").strip().lower() == "test":
        return DEFAULT_MUNICIPIO
    raw = getattr(tenant, "factus_municipality_id", None)
    if raw is None:
        return DEFAULT_MUNICIPIO
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if _looks_divipola(digits):
        return digits
    return DEFAULT_MUNICIPIO
