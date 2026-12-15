from decimal import Decimal

import pytest

from app.services.descuento_caja import (
    DescuentoCajaError,
    normalizar_descuento_autorizado,
    split_gravado_excluido,
    validar_descuento_caja,
)

PLENA = Decimal("180000")
SERVICIO = Decimal("140000")
TERCEROS = Decimal("40000")


def _validar(**kwargs):
    base = dict(
        habilitado=True,
        descuento=Decimal("15000"),
        aplica_rtm=True,
        factura_electronica=False,
        valor_pleno=PLENA,
        valor_servicio=SERVICIO,
        valor_terceros=TERCEROS,
    )
    base.update(kwargs)
    return validar_descuento_caja(**base)


def test_vacio_es_cero():
    assert normalizar_descuento_autorizado(None) == 0
    assert _validar(descuento=Decimal("0"), habilitado=False) == 0


def test_sin_switch_rechaza():
    with pytest.raises(DescuentoCajaError, match="no tiene descuento"):
        _validar(habilitado=False)


def test_rebaja_dentro_del_servicio():
    assert _validar() == Decimal("15000")


def test_no_puede_comerse_los_terceros():
    with pytest.raises(DescuentoCajaError, match="descuento máximo"):
        _validar(descuento=Decimal("150000"))


def test_factura_electronica_no_acepta_descuento():
    with pytest.raises(DescuentoCajaError, match="sin factura electrónica"):
        _validar(factura_electronica=True)


def test_preventiva_peritaje_y_exento_no():
    with pytest.raises(DescuentoCajaError, match="tarifa"):
        _validar(aplica_rtm=False)


def test_tarifa_distinta_a_la_placa_no_se_adivina():
    with pytest.raises(DescuentoCajaError, match="no coincide"):
        _validar(valor_pleno=Decimal("100000"))


def test_centavos_no():
    with pytest.raises(DescuentoCajaError, match="sin centavos"):
        normalizar_descuento_autorizado(Decimal("10.5"))


def test_entero_con_decimal_cero_si_pasa():
    assert normalizar_descuento_autorizado(Decimal("15000.0")) == Decimal("15000")


def test_split_deja_terceros_enteros_y_rebaja_el_servicio():
    gravado, excluido = split_gravado_excluido(
        monto_cobrado=Decimal("165000"),
        descuento=Decimal("15000"),
        valor_servicio=SERVICIO,
        valor_terceros=TERCEROS,
    )
    assert gravado == Decimal("125000")
    assert excluido == TERCEROS


def test_split_sin_descuento_conserva_el_servicio():
    gravado, excluido = split_gravado_excluido(
        monto_cobrado=PLENA,
        descuento=Decimal("0"),
        valor_servicio=SERVICIO,
        valor_terceros=TERCEROS,
    )
    assert gravado == SERVICIO
    assert excluido == TERCEROS
