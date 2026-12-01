from datetime import date
from decimal import Decimal

import pytest

from app.services.payroll_math import (
    SMMLV,
    accrued_benefits,
    auto_days_worked,
    figures_for,
    hours_in_month,
    liquidate,
    peso,
    sunday_factor,
)


def test_sueldo_mes_completo_y_aportes_4_por_ciento():
    result = liquidate(
        salary=4_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=False,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result.days_worked == 30
    assert result.sueldo == 4_000_000
    assert result.auxilio == 0  # más de 2 mínimos (3.501.810)
    assert result.ibc == 4_000_000
    assert result.salud == 160_000
    assert result.pension == 160_000
    assert result.solidaridad == 0
    assert result.devengado == 4_000_000
    assert result.neto == 3_680_000


def test_auxilio_si_gana_hasta_dos_minimos():
    result = liquidate(
        salary=SMMLV,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=False,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result.auxilio == 249_095
    assert result.ibc == SMMLV  # auxilio no entra al IBC
    assert result.devengado == SMMLV + 249_095


def test_dias_ingreso_mitad_de_mes():
    days = auto_days_worked(date(2026, 11, 16), None, 2026, 11, 0)
    assert days == 15
    result = liquidate(
        salary=3_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 11, 16),
        exit=None,
        days_touched=False,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result.days_worked == 15
    assert result.sueldo == 1_500_000


def test_incapacidad_resta_dias_y_empresa_paga_dos():
    result = liquidate(
        salary=3_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=False,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=5,
        loan=0,
        libranza=0,
    )
    assert result.days_worked == 25
    assert result.incapacidad_empresa == 200_000  # 2 * 100_000


def test_hora_ordinaria_y_extra_diurna_julio_2026():
    assert hours_in_month(2026, 11) == 210
    assert sunday_factor(2026, 11) == Decimal("1.90")
    result = liquidate(
        salary=2_100_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=True,
        days_worked=30,
        extra_diurna=10,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result.hora_ordinaria == 10_000
    assert result.extra_diurna_pago == 125_000


def test_quincena_descuentos_van_en_la_segunda():
    result = liquidate(
        salary=4_000_000,
        integral=False,
        pay_period="quincena",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=True,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result.primera_quincena == 2_000_000
    assert result.segunda_quincena == result.neto - 2_000_000
    assert result.segunda_quincena == 1_680_000


def test_redondeo_medio_hacia_arriba():
    assert peso(Decimal("1.5")) == 2
    assert peso(Decimal("2.5")) == 3


def test_exoneracion_parafiscales_bajo_10_minimos():
    result = liquidate(
        salary=2_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=True,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
        risk_class=1,
    )
    assert result.exonerado_parafiscales is True
    assert result.pila_salud == 0
    assert result.pila_sena == 0
    assert result.pila_icbf == 0
    assert result.pila_pension == 240_000
    assert result.pila_caja == 80_000


def test_prestaciones_causadas_mes_de_ingreso_con_extras():
    result = accrued_benefits(
        salary=2_000_000,
        integral=False,
        entry=date(2026, 11, 1),
        exit=None,
        year=2026,
        month=11,
        extras_semester=180_952,
        extras_year=180_952,
    )
    assert result.days_semester == 30
    assert result.days_year == 30
    assert result.prima == 202_504
    assert result.cesantias == 202_504
    assert result.intereses == 2_025
    assert result.vacaciones == 83_333
    assert result.vacaciones_days == Decimal("1.3")


def test_cifras_siguen_el_anio_liquidado_no_el_de_hoy():
    fig_2025 = figures_for(2025)
    fig_2026 = figures_for(2026)
    assert fig_2025.smmlv == 1_423_500
    assert fig_2025.auxilio == 200_000
    assert fig_2026.smmlv == SMMLV
    assert fig_2026.auxilio == 249_095
    result_2025 = liquidate(
        salary=fig_2025.smmlv,
        integral=False,
        pay_period="mes",
        year=2025,
        month=11,
        entry=date(2025, 1, 1),
        exit=None,
        days_touched=False,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result_2025.auxilio == 200_000
    assert result_2025.ibc == fig_2025.smmlv
    with pytest.raises(ValueError, match="Faltan el salario mínimo"):
        figures_for(2027)


def test_fsp_se_calcula_sobre_el_ibc():
    base = liquidate(
        salary=6_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=True,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert base.ibc == 6_000_000
    assert base.solidaridad == 0
    with_extras = liquidate(
        salary=6_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=True,
        days_worked=30,
        extra_diurna=96,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert with_extras.ibc > 4 * SMMLV
    assert with_extras.solidaridad == peso(Decimal(with_extras.ibc) * Decimal("0.01"))


def test_ibc_no_pasa_de_25_minimos():
    result = liquidate(
        salary=50_000_000,
        integral=False,
        pay_period="mes",
        year=2026,
        month=11,
        entry=date(2026, 1, 1),
        exit=None,
        days_touched=True,
        days_worked=30,
        extra_diurna=0,
        extra_nocturna=0,
        extra_domingo=0,
        incapacity_days=0,
        loan=0,
        libranza=0,
    )
    assert result.ibc == 25 * SMMLV
    assert result.salud == peso(Decimal(result.ibc) * Decimal("0.04"))


def test_salario_integral_no_causa_prima_ni_cesantias():
    result = accrued_benefits(
        salary=20_000_000,
        integral=True,
        entry=date(2026, 1, 1),
        exit=None,
        year=2026,
        month=11,
    )
    assert result.prima == 0
    assert result.cesantias == 0
    assert result.intereses == 0
    assert result.vacaciones > 0
