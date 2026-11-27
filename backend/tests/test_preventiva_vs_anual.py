"""Preventiva no abre reinspección RTM ni consume el año de la anual (sin BD)."""
from datetime import datetime, timezone
from types import SimpleNamespace

from app.api.v1.endpoints.vehiculos import (
    PREVENTIVA_MAX_PAGADAS_ANIO,
    _bounds_anio_calendario_co,
    _build_reinspeccion_context_for_origen,
    _debe_bloquear_duplicidad_en_proceso,
    _es_servicio_obligatorio,
    _es_servicio_preventiva,
    _es_tramite_sin_cobro,
    _limpiar_vinculo_reinspeccion,
    tenant_cobra_preventiva_sin_factus,
)
from app.models.vehiculo import EstadoVehiculo, VehiculoProceso


def test_preventiva_no_es_servicio_obligatorio():
    assert _es_servicio_preventiva("preventiva") is True
    assert _es_servicio_obligatorio("preventiva") is False
    assert _es_servicio_obligatorio("liviano_particular") is True
    assert _es_servicio_obligatorio("pruebas_auditoria") is False


def test_pagado_preventiva_permite_nueva_anual():
    existente = SimpleNamespace(estado=EstadoVehiculo.PAGADO, tipo_vehiculo="preventiva")
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente, tipo_vehiculo_nuevo="liviano_particular"
        )
        is False
    )


def test_pagado_anual_permite_preventiva():
    existente = SimpleNamespace(estado=EstadoVehiculo.PAGADO, tipo_vehiculo="liviano_particular")
    assert (
        _debe_bloquear_duplicidad_en_proceso(existente, tipo_vehiculo_nuevo="preventiva")
        is False
    )


def test_pagado_anual_bloquea_otra_anual():
    existente = SimpleNamespace(estado=EstadoVehiculo.PAGADO, tipo_vehiculo="liviano_particular")
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente, tipo_vehiculo_nuevo="liviano_publico"
        )
        is True
    )


def test_registrado_siempre_bloquea_otra_placa():
    existente = SimpleNamespace(estado=EstadoVehiculo.REGISTRADO, tipo_vehiculo="preventiva")
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente, tipo_vehiculo_nuevo="liviano_particular"
        )
        is True
    )
    existente_anual = SimpleNamespace(
        estado=EstadoVehiculo.REGISTRADO, tipo_vehiculo="liviano_particular"
    )
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente_anual, tipo_vehiculo_nuevo="preventiva"
        )
        is True
    )


def test_origen_preventiva_no_es_elegible_reinspeccion_sin_db():
    origen = SimpleNamespace(
        tipo_vehiculo="preventiva",
        fecha_registro=datetime(2026, 6, 18, 12, 0, tzinfo=timezone.utc),
        id="origen-preventiva",
    )
    ctx = _build_reinspeccion_context_for_origen(
        None,  # type: ignore[arg-type]
        tenant_id="tenant",  # type: ignore[arg-type]
        origen=origen,  # type: ignore[arg-type]
    )
    assert ctx["elegible"] is False
    assert "preventiva" in (ctx["motivo"] or "").lower()


def test_limpiar_vinculo_reinspeccion_quita_exenta():
    vehiculo = VehiculoProceso()
    vehiculo.reinspeccion_origen_id = "adef8898-db1c-4636-bda5-5eadf529ba4a"
    vehiculo.reinspeccion_exenta = True
    vehiculo.reinspeccion_intento = 2
    vehiculo.reinspeccion_vence_at = datetime(2026, 7, 3)
    _limpiar_vinculo_reinspeccion(vehiculo)
    assert vehiculo.reinspeccion_exenta is False
    assert vehiculo.reinspeccion_origen_id is None
    assert vehiculo.reinspeccion_intento == 1
    assert vehiculo.reinspeccion_vence_at is None


def test_ciclo_preventiva_no_parte_de_origen_rtm():
    origen = SimpleNamespace(
        tipo_vehiculo="liviano_particular",
        fecha_registro=datetime(2026, 6, 18, 12, 0, tzinfo=timezone.utc),
        id="origen-rtm",
    )
    ctx = _build_reinspeccion_context_for_origen(
        None,  # type: ignore[arg-type]
        tenant_id="tenant",  # type: ignore[arg-type]
        origen=origen,  # type: ignore[arg-type]
        ciclo_preventiva=True,
    )
    assert ctx["elegible"] is False
    assert "preventiva" in (ctx["motivo"] or "").lower()


def test_origen_preventiva_sigue_fuera_de_cadena_rtm():
    origen = SimpleNamespace(
        tipo_vehiculo="preventiva",
        fecha_registro=datetime(2026, 6, 18, 12, 0, tzinfo=timezone.utc),
        id="origen-preventiva",
    )
    ctx = _build_reinspeccion_context_for_origen(
        None,  # type: ignore[arg-type]
        tenant_id="tenant",  # type: ignore[arg-type]
        origen=origen,  # type: ignore[arg-type]
        ciclo_preventiva=False,
    )
    assert ctx["elegible"] is False
    assert "rtm anual" in (ctx["motivo"] or "").lower()


def test_tope_preventivas_es_seis_por_anio():
    assert PREVENTIVA_MAX_PAGADAS_ANIO == 6
    start, end = _bounds_anio_calendario_co(2026)
    # 1 ene 2026 00:00 Colombia = 05:00 UTC (sin DST).
    assert start == datetime(2026, 1, 1, 5, 0, 0)
    assert end == datetime(2027, 1, 1, 5, 0, 0)


def test_preventiva_paga_no_es_exenta_pero_reingreso_si():
    assert _es_tramite_sin_cobro("preventiva", False) is False
    assert _es_tramite_sin_cobro("preventiva", True) is True
    assert _es_tramite_sin_cobro("liviano_particular", True) is True


def test_calidad_separa_ciclo_preventiva_de_rtm():
    from app.api.v1.endpoints.quality import _filtros_mismo_ciclo_servicio

    prev = _filtros_mismo_ciclo_servicio("preventiva")
    rtm = _filtros_mismo_ciclo_servicio("liviano_particular")
    assert len(prev) == 1
    assert len(rtm) == 1
    assert str(prev[0]) != str(rtm[0])


def test_email_rechazo_diferencia_preventiva_y_rtm():
    from app.utils.email import generar_email_rechazo_reinspeccion_cliente

    rtm = generar_email_rechazo_reinspeccion_cliente(
        "CDA Prueba", "Ana Perez", "SMJ084", "Frenos desgastados"
    )
    prev = generar_email_rechazo_reinspeccion_cliente(
        "CDA Prueba",
        "Ana Perez",
        "SMJ084",
        "Frenos desgastados",
        es_preventiva=True,
    )
    assert "inspección RTM" in rtm
    assert "técnico-mecánica" in rtm
    assert "inspección preventiva" not in rtm
    assert "Frenos desgastados" in rtm
    assert "15 días" in rtm

    assert "inspección preventiva" in prev
    assert "reingreso de preventiva" in prev
    assert "inspección RTM" not in prev
    assert "técnico-mecánica" not in prev
    assert "Frenos desgastados" in prev
    assert "15 días" in prev


def test_flag_preventiva_sin_factus_apagado_por_defecto():
    assert tenant_cobra_preventiva_sin_factus(None) is False
    assert tenant_cobra_preventiva_sin_factus(SimpleNamespace()) is False
    assert tenant_cobra_preventiva_sin_factus(SimpleNamespace(preventiva_sin_factus=False)) is False
    assert tenant_cobra_preventiva_sin_factus(SimpleNamespace(preventiva_sin_factus=True)) is True
