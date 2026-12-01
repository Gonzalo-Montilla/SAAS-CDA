"""Liquidación de nómina Colombia (corte 1). No habla con la DIAN ni con la base."""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

MES_COMERCIAL = 30
IBC_TOPE_SMMLV = 25


@dataclass(frozen=True)
class YearFigures:
    year: int
    smmlv: int
    auxilio: int
    decree_smmlv: str
    decree_auxilio: str


YEAR_FIGURES: dict[int, YearFigures] = {
    2023: YearFigures(2023, 1_160_000, 140_606, "Decreto 2613 de 2022", "Decreto 2614 de 2022"),
    2024: YearFigures(2024, 1_300_000, 162_000, "Decreto 2292 de 2023", "Decreto 2293 de 2023"),
    2025: YearFigures(2025, 1_423_500, 200_000, "Decreto 2227 de 2024", "Decreto 2228 de 2024"),
    2026: YearFigures(2026, 1_750_905, 249_095, "Decreto 1469 de 2025", "Decreto 1470 de 2025"),
}

# Alias del año vigente en el producto; los cálculos usan figures_for(año del mes).
SMMLV = YEAR_FIGURES[2026].smmlv
AUXILIO_TRANSPORTE = YEAR_FIGURES[2026].auxilio

ARL_PCT = {
    1: Decimal("0.00522"),
    2: Decimal("0.01044"),
    3: Decimal("0.02436"),
    4: Decimal("0.04350"),
    5: Decimal("0.06960"),
}


def peso(value: Decimal | int | float | str) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def figures_for(year: int) -> YearFigures:
    fig = YEAR_FIGURES.get(int(year))
    if fig is None:
        raise ValueError(
            f"Faltan el salario mínimo y el auxilio de transporte de {year}. "
            "Hay que cargarlos antes de liquidar ese año; no se inventan."
        )
    return fig


def hours_in_month(year: int, month: int) -> int:
    start = date(year, month, 1)
    if start >= date(2026, 7, 15):
        return 210
    if start >= date(2025, 7, 15):
        return 220
    if start >= date(2024, 7, 15):
        return 230
    return 240


def sunday_factor(year: int, month: int) -> Decimal:
    start = date(year, month, 1)
    if start >= date(2027, 7, 1):
        return Decimal("2.00")
    if start >= date(2026, 7, 1):
        return Decimal("1.90")
    if start >= date(2025, 7, 1):
        return Decimal("1.80")
    return Decimal("1.75")


def fsp_rate(ibc: int, smmlv: int) -> Decimal:
    if smmlv <= 0 or ibc <= 0:
        return Decimal("0")
    ratio = Decimal(ibc) / Decimal(smmlv)
    if ratio <= 4:
        return Decimal("0")
    if ratio <= 16:
        return Decimal("0.01")
    if ratio <= 17:
        return Decimal("0.012")
    if ratio <= 18:
        return Decimal("0.014")
    if ratio <= 19:
        return Decimal("0.016")
    if ratio <= 20:
        return Decimal("0.018")
    return Decimal("0.02")


def employee_in_period(entry: date, exit: date | None, year: int, month: int) -> bool:
    period_start = date(year, month, 1)
    period_end = date(year, month, calendar.monthrange(year, month)[1])
    if entry > period_end:
        return False
    if exit is not None and exit < period_start:
        return False
    return True


def auto_days_worked(entry: date, exit: date | None, year: int, month: int, incapacity_days: int) -> int:
    """Días del 1 al 30, recortados por ingreso/salida, menos incapacidad."""
    if not employee_in_period(entry, exit, year, month):
        return 0
    start = 1
    end = MES_COMERCIAL
    if entry.year == year and entry.month == month:
        start = min(entry.day, MES_COMERCIAL)
    if exit is not None and exit.year == year and exit.month == month:
        end = min(exit.day, MES_COMERCIAL)
    if start > end:
        return 0
    raw = end - start + 1
    incap = max(0, int(incapacity_days))
    return max(0, raw - incap)


def validate_hours(hours: Decimal | int | float | str) -> Decimal:
    value = Decimal(str(hours))
    if value < 0 or value > 96:
        raise ValueError("Las horas extra de un bloque no pueden ser negativas ni mayores a 96.")
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PayrollMathResult:
    in_period: bool
    days_worked: int
    sueldo: int
    auxilio: int
    extra_diurna_pago: int
    extra_nocturna_pago: int
    extra_domingo_pago: int
    incapacidad_empresa: int
    salud: int
    pension: int
    solidaridad: int
    solidaridad_pct: Decimal
    prestamo: int
    libranza: int
    devengado: int
    deducido: int
    neto: int
    primera_quincena: int
    segunda_quincena: int
    ibc: int
    pila_pension: int
    pila_arl: int
    pila_caja: int
    pila_salud: int
    pila_sena: int
    pila_icbf: int
    pila_total: int
    exonerado_parafiscales: bool
    hora_ordinaria: int


@dataclass(frozen=True)
class AccruedBenefits:
    days_semester: int
    days_year: int
    prima: int
    cesantias: int
    intereses: int
    vacaciones: int
    vacaciones_days: Decimal


def auxilio_ficha(salary: int, integral: bool, year: int) -> int:
    fig = figures_for(year)
    if integral or salary > (2 * fig.smmlv):
        return 0
    return fig.auxilio


def accrued_benefits(
    *,
    salary: int,
    integral: bool,
    entry: date,
    exit: date | None,
    year: int,
    month: int,
    extras_semester: int = 0,
    extras_year: int = 0,
) -> AccruedBenefits:
    """Prestaciones causadas hasta el mes visto. No son un pago."""
    if not employee_in_period(entry, exit, year, month):
        return AccruedBenefits(
            days_semester=0,
            days_year=0,
            prima=0,
            cesantias=0,
            intereses=0,
            vacaciones=0,
            vacaciones_days=Decimal("0"),
        )
    start_sem = 1 if month <= 6 else 7
    days_sem = sum(auto_days_worked(entry, exit, year, m, 0) for m in range(start_sem, month + 1))
    days_year = sum(auto_days_worked(entry, exit, year, m, 0) for m in range(1, month + 1))
    base = salary + auxilio_ficha(salary, integral, year)
    extras_sem = peso(Decimal(max(0, int(extras_semester))) / Decimal(12))
    extras_yr = peso(Decimal(max(0, int(extras_year))) / Decimal(12))
    if integral:
        prima = cesantias = intereses = 0
    else:
        prima = peso(Decimal(base) * Decimal(days_sem) / Decimal(360)) + extras_sem
        cesantias = peso(Decimal(base) * Decimal(days_year) / Decimal(360)) + extras_yr
        intereses = peso(Decimal(cesantias) * Decimal("0.12") * Decimal(days_year) / Decimal(360))
    vacaciones = peso(Decimal(salary) * Decimal(days_year) / Decimal(720))
    vac_days = (Decimal(15) * Decimal(days_year) / Decimal(360)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return AccruedBenefits(
        days_semester=days_sem,
        days_year=days_year,
        prima=prima,
        cesantias=cesantias,
        intereses=intereses,
        vacaciones=vacaciones,
        vacaciones_days=vac_days,
    )


def liquidate(
    *,
    salary: int,
    integral: bool,
    pay_period: str,
    year: int,
    month: int,
    entry: date,
    exit: date | None,
    days_touched: bool,
    days_worked: int,
    extra_diurna: Decimal | int | float | str,
    extra_nocturna: Decimal | int | float | str,
    extra_domingo: Decimal | int | float | str,
    incapacity_days: int,
    loan: int,
    libranza: int,
    risk_class: int = 1,
) -> PayrollMathResult:
    fig = figures_for(year)
    in_period = employee_in_period(entry, exit, year, month)
    incap = max(0, int(incapacity_days))
    if days_touched:
        days = max(0, min(MES_COMERCIAL, int(days_worked)))
    else:
        days = auto_days_worked(entry, exit, year, month, incap)

    if days + incap > MES_COMERCIAL:
        raise ValueError("Días trabajados más incapacidad no pueden pasar de 30.")

    he_d = validate_hours(extra_diurna)
    he_n = validate_hours(extra_nocturna)
    he_s = validate_hours(extra_domingo)

    if not in_period:
        zero = PayrollMathResult(
            in_period=False,
            days_worked=0,
            sueldo=0,
            auxilio=0,
            extra_diurna_pago=0,
            extra_nocturna_pago=0,
            extra_domingo_pago=0,
            incapacidad_empresa=0,
            salud=0,
            pension=0,
            solidaridad=0,
            solidaridad_pct=Decimal("0"),
            prestamo=0,
            libranza=0,
            devengado=0,
            deducido=0,
            neto=0,
            primera_quincena=0,
            segunda_quincena=0,
            ibc=0,
            pila_pension=0,
            pila_arl=0,
            pila_caja=0,
            pila_salud=0,
            pila_sena=0,
            pila_icbf=0,
            pila_total=0,
            exonerado_parafiscales=True,
            hora_ordinaria=0,
        )
        return zero

    monthly_hours = Decimal(hours_in_month(year, month))
    hora = peso(Decimal(salary) / monthly_hours) if monthly_hours else 0
    factor_dom = sunday_factor(year, month)

    sueldo = peso(Decimal(salary) * Decimal(days) / Decimal(MES_COMERCIAL))
    aplica_auxilio = (not integral) and salary <= (2 * fig.smmlv)
    auxilio = peso(Decimal(fig.auxilio) * Decimal(days) / Decimal(MES_COMERCIAL)) if aplica_auxilio else 0
    extra_d = peso(Decimal(hora) * he_d * Decimal("1.25"))
    extra_n = peso(Decimal(hora) * he_n * Decimal("1.75"))
    extra_s = peso(Decimal(hora) * he_s * factor_dom)
    dias_inc_empresa = min(2, incap)
    diario = peso(Decimal(salary) / Decimal(MES_COMERCIAL))
    incapacidad = diario * dias_inc_empresa

    devengado = sueldo + auxilio + extra_d + extra_n + extra_s + incapacidad
    ibc_base = sueldo + extra_d + extra_n + extra_s + incapacidad
    ibc = peso(Decimal(ibc_base) * Decimal("0.70")) if integral else ibc_base
    ibc_tope = fig.smmlv * IBC_TOPE_SMMLV
    if ibc > ibc_tope:
        ibc = ibc_tope

    salud = peso(Decimal(ibc) * Decimal("0.04"))
    pension = peso(Decimal(ibc) * Decimal("0.04"))
    fsp_pct = fsp_rate(ibc, fig.smmlv)
    solidaridad = peso(Decimal(ibc) * fsp_pct) if fsp_pct > 0 else 0
    prestamo = max(0, int(loan))
    lib = max(0, int(libranza))
    deducido = salud + pension + solidaridad + prestamo + lib
    neto = devengado - deducido

    primera = 0
    segunda = 0
    if pay_period == "quincena":
        primera = peso(Decimal(sueldo) / 2) + peso(Decimal(auxilio) / 2)
        segunda = neto - primera

    risk = risk_class if risk_class in ARL_PCT else 1
    pila_pension = peso(Decimal(ibc) * Decimal("0.12"))
    pila_arl = peso(Decimal(ibc) * ARL_PCT[risk])
    pila_caja = peso(Decimal(ibc) * Decimal("0.04"))
    exonerado = salary < (10 * fig.smmlv)
    pila_salud = 0 if exonerado else peso(Decimal(ibc) * Decimal("0.085"))
    pila_sena = 0 if exonerado else peso(Decimal(ibc) * Decimal("0.02"))
    pila_icbf = 0 if exonerado else peso(Decimal(ibc) * Decimal("0.03"))
    pila_total = pila_pension + pila_arl + pila_caja + pila_salud + pila_sena + pila_icbf

    return PayrollMathResult(
        in_period=True,
        days_worked=days,
        sueldo=sueldo,
        auxilio=auxilio,
        extra_diurna_pago=extra_d,
        extra_nocturna_pago=extra_n,
        extra_domingo_pago=extra_s,
        incapacidad_empresa=incapacidad,
        salud=salud,
        pension=pension,
        solidaridad=solidaridad,
        solidaridad_pct=fsp_pct,
        prestamo=prestamo,
        libranza=lib,
        devengado=devengado,
        deducido=deducido,
        neto=neto,
        primera_quincena=primera,
        segunda_quincena=segunda,
        ibc=ibc,
        pila_pension=pila_pension,
        pila_arl=pila_arl,
        pila_caja=pila_caja,
        pila_salud=pila_salud,
        pila_sena=pila_sena,
        pila_icbf=pila_icbf,
        pila_total=pila_total,
        exonerado_parafiscales=exonerado,
        hora_ordinaria=hora,
    )
