"""Recaudo electrónico: destinos, canal y no mezcla con caja fuerte (sin BD)."""
from decimal import Decimal

import pytest
from fastapi import HTTPException

from types import SimpleNamespace

from datetime import date

from app.services.recaudo import (
    MENSAJE_CANAL_OBLIGATORIO,
    destino_recaudo_desde_metodo,
    exigir_canal_transferencia,
    monto_con_signo,
    necesita_canal_transferencia,
    nombre_cuenta_principal,
    plan_asientos_recaudo,
    plan_barrido,
    plan_conciliacion_datafono,
    plan_movimiento_fuente_recaudo,
    resolver_destino_origen,
    resolver_rango_recaudo,
    saldos_por_destino,
)


def test_debito_va_a_cuenta_principal_con_etiqueta_datafono():
    assert resolver_destino_origen("tarjeta_debito") == (
        "cuenta_principal",
        "datafono_debito",
    )


def test_credito_va_a_cuenta_principal_con_etiqueta_datafono():
    assert resolver_destino_origen("tarjeta_credito") == (
        "cuenta_principal",
        "datafono_credito",
    )


def test_transferencia_nequi_no_va_a_cuenta_principal():
    assert resolver_destino_origen("transferencia", "nequi") == ("nequi", "transferencia")
    assert resolver_destino_origen("transferencia", "daviplata") == (
        "daviplata",
        "transferencia",
    )
    assert resolver_destino_origen("transferencia", "cuenta_principal") == (
        "cuenta_principal",
        "transferencia",
    )
    assert resolver_destino_origen("transferencia", "bancolombia") == (
        "cuenta_principal",
        "transferencia",
    )


def test_efectivo_y_cartera_no_asientan_recaudo():
    assert resolver_destino_origen("efectivo") is None
    assert resolver_destino_origen("credismart") is None
    assert resolver_destino_origen("sistecredito") is None
    assert resolver_destino_origen("reinspeccion_exenta") is None


def test_transferencia_sin_canal_no_asienta():
    assert resolver_destino_origen("transferencia") is None
    assert resolver_destino_origen("transferencia", "") is None


def test_plan_mixto_nequi_y_debito_asientan_recaudo_aparte():
    asientos = plan_asientos_recaudo(
        [
            ("efectivo", Decimal("200000"), None),
            ("tarjeta_debito", Decimal("80000"), None),
            ("transferencia", Decimal("102900"), "nequi"),
        ]
    )
    destinos = {(a["destino"], a["origen"], a["monto"]) for a in asientos}
    assert destinos == {
        ("cuenta_principal", "datafono_debito", Decimal("80000")),
        ("nequi", "transferencia", Decimal("102900")),
    }


def test_plan_mixto_transferencia_sin_canal_no_asienta_esa_porcion():
    """Último recaudo: el API ya 400 si mixto trae transferencia sin destino."""
    asientos = plan_asientos_recaudo(
        [
            ("efectivo", Decimal("100000"), None),
            ("transferencia", Decimal("50000"), None),
        ]
    )
    assert asientos == []


def test_saldos_mixto_van_al_detalle_que_escoja_el_cajero():
    asientos = plan_asientos_recaudo(
        [
            ("efectivo", Decimal("200000"), None),
            ("tarjeta_debito", Decimal("80000"), None),
            ("transferencia", Decimal("102900"), "nequi"),
        ]
    )
    rows = [
        SimpleNamespace(destino=a["destino"], tipo="ingreso", monto=a["monto"])
        for a in asientos
    ]
    saldos = saldos_por_destino(rows)
    assert saldos["nequi"] == Decimal("102900")
    assert saldos["cuenta_principal"] == Decimal("80000")
    assert saldos["daviplata"] == Decimal("0")


def test_plan_mixto_solo_porcion_electronica():
    asientos = plan_asientos_recaudo(
        [
            ("efectivo", Decimal("100000"), None),
            ("transferencia", Decimal("117586"), "cuenta_principal"),
            ("credismart", Decimal("50000"), None),
        ]
    )
    assert len(asientos) == 1
    assert asientos[0]["destino"] == "cuenta_principal"
    assert asientos[0]["origen"] == "transferencia"
    assert asientos[0]["monto"] == Decimal("117586")


def test_plan_omite_cero_y_preventiva_exenta():
    assert plan_asientos_recaudo([("tarjeta_debito", Decimal("0"), None)]) == []
    assert plan_asientos_recaudo([("reinspeccion_exenta", Decimal("0"), None)]) == []


def test_plan_no_mezcla_con_caja_fuerte():
    """Los asientos son recaudo; ninguna clave de tesorería/caja fuerte."""
    asientos = plan_asientos_recaudo([("tarjeta_debito", "980000", None)])
    assert asientos[0]["destino"] == "cuenta_principal"
    assert "traslado_caja" not in asientos[0]
    assert "categoria_ingreso" not in asientos[0]


def test_cambio_debito_a_efectivo_deja_de_asentar():
    antes = plan_asientos_recaudo([("tarjeta_debito", Decimal("200000"), None)])
    despues = plan_asientos_recaudo([("efectivo", Decimal("200000"), None)])
    assert len(antes) == 1
    assert despues == []


def test_canal_obligatorio_en_transferencia():
    assert necesita_canal_transferencia("transferencia") is True
    with pytest.raises(HTTPException) as exc:
        exigir_canal_transferencia("transferencia", None)
    assert exc.value.status_code == 400
    assert MENSAJE_CANAL_OBLIGATORIO in str(exc.value.detail)


def test_canal_obligatorio_en_mixto_con_transferencia():
    with pytest.raises(HTTPException):
        exigir_canal_transferencia("mixto", None, {"efectivo": 100, "transferencia": 50})
    assert exigir_canal_transferencia("mixto", "nequi", {"efectivo": 100, "transferencia": 50}) == "nequi"
    assert exigir_canal_transferencia("transferencia", "cuenta_principal") == "cuenta_principal"
    assert exigir_canal_transferencia("transferencia", "bancolombia") == "cuenta_principal"


def test_nombre_cuenta_principal_es_del_cda_no_un_banco_fijo():
    assert nombre_cuenta_principal(None) == "Cuenta principal"
    assert nombre_cuenta_principal(SimpleNamespace()) == "Cuenta principal"
    assert nombre_cuenta_principal(SimpleNamespace(cuenta_principal_nombre="  ")) == "Cuenta principal"
    assert nombre_cuenta_principal(SimpleNamespace(cuenta_principal_nombre="Davivienda")) == "Davivienda"


def test_canal_no_se_pide_en_debito_ni_mixto_sin_transferencia():
    assert exigir_canal_transferencia("tarjeta_debito", None) is None
    assert exigir_canal_transferencia("mixto", None, {"efectivo": 100, "tarjeta_debito": 50}) is None
    assert exigir_canal_transferencia("efectivo", None) is None


def test_barrido_nequi_sale_de_billetera_y_entra_a_principal():
    asientos = plan_barrido("nequi", Decimal("250000"), Decimal("250000"))
    assert asientos[0] == {
        "tipo": "egreso",
        "destino": "nequi",
        "origen": "barrido",
        "monto": Decimal("250000"),
    }
    assert asientos[1]["destino"] == "cuenta_principal"
    assert asientos[1]["tipo"] == "ingreso"
    assert "traslado_caja" not in asientos[0]


def test_barrido_no_puede_exceder_saldo():
    with pytest.raises(HTTPException) as exc:
        plan_barrido("daviplata", Decimal("100"), Decimal("50"))
    assert exc.value.status_code == 400


def test_barrido_no_acepta_cuenta_principal():
    with pytest.raises(HTTPException):
        plan_barrido("cuenta_principal", Decimal("100"), Decimal("100"))


def test_conciliacion_datafono_es_comision_no_traslado():
    asiento = plan_conciliacion_datafono(Decimal("1000000"), Decimal("970000"))
    assert asiento["tipo"] == "egreso"
    assert asiento["destino"] == "cuenta_principal"
    assert asiento["origen"] == "comision_datafono"
    assert asiento["monto"] == Decimal("30000")


def test_conciliacion_rechaza_neto_mayor_al_bruto():
    with pytest.raises(HTTPException):
        plan_conciliacion_datafono(Decimal("100000"), Decimal("110000"))


def test_saldos_tras_barrido_y_comision():
    rows = [
        SimpleNamespace(destino="nequi", tipo="ingreso", monto=Decimal("250000")),
        SimpleNamespace(destino="cuenta_principal", tipo="ingreso", monto=Decimal("980000")),
        SimpleNamespace(destino="nequi", tipo="egreso", monto=Decimal("250000")),
        SimpleNamespace(destino="cuenta_principal", tipo="ingreso", monto=Decimal("250000")),
        SimpleNamespace(destino="cuenta_principal", tipo="egreso", monto=Decimal("30000")),
    ]
    saldos = saldos_por_destino(rows)
    assert saldos["nequi"] == Decimal("0")
    assert saldos["cuenta_principal"] == Decimal("1200000")
    assert saldos["daviplata"] == Decimal("0")


def test_monto_con_signo_egreso():
    assert monto_con_signo("egreso", 30000) == Decimal("-30000")
    assert monto_con_signo("ingreso", 30000) == Decimal("30000")


def test_fuente_tesoreria_nequi_mueve_recaudo():
    assert destino_recaudo_desde_metodo("nequi") == "nequi"
    assert destino_recaudo_desde_metodo("daviplata") == "daviplata"
    assert destino_recaudo_desde_metodo("cuenta_principal") == "cuenta_principal"
    assert destino_recaudo_desde_metodo("transferencia") == "cuenta_principal"
    assert destino_recaudo_desde_metodo("consignacion") == "cuenta_principal"
    assert destino_recaudo_desde_metodo("efectivo") is None
    assert destino_recaudo_desde_metodo("cheque") is None


def test_egreso_nequi_pide_saldo_en_esa_fuente():
    asiento = plan_movimiento_fuente_recaudo("nequi", "egreso", Decimal("50000"), Decimal("218186"))
    assert asiento["destino"] == "nequi"
    assert asiento["tipo"] == "egreso"
    assert asiento["origen"] == "tesoreria"
    with pytest.raises(HTTPException) as exc:
        plan_movimiento_fuente_recaudo("nequi", "egreso", Decimal("50000"), Decimal("10000"))
    assert exc.value.status_code == 400


def test_rango_recaudo_invierte_si_hasta_es_menor():
    d0, d1 = resolver_rango_recaudo(None, date(2026, 11, 27), date(2026, 11, 20))
    assert d0 == date(2026, 11, 20)
    assert d1 == date(2026, 11, 27)


def test_rango_recaudo_rechaza_mas_de_90_dias():
    with pytest.raises(HTTPException) as exc:
        resolver_rango_recaudo(None, date(2026, 1, 1), date(2026, 6, 1))
    assert exc.value.status_code == 400


def test_prestamo_a_cuenta_principal_es_ingreso_de_recaudo():
    asiento = plan_movimiento_fuente_recaudo(
        "cuenta_principal", "ingreso", Decimal("10000000"), Decimal("0")
    )
    assert asiento["destino"] == "cuenta_principal"
    assert asiento["tipo"] == "ingreso"
    assert asiento["origen"] == "tesoreria"
