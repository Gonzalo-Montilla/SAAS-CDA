"""Peritaje no consume el año de la RTM y no se abre junto con otro trámite (sin BD)."""
from datetime import datetime, timezone
from types import SimpleNamespace

from app.api.v1.endpoints.quality import _resolver_resultado_cierre_actual
from app.api.v1.endpoints.vehiculos import (
    _build_reinspeccion_context_for_origen,
    _debe_bloquear_duplicidad_en_proceso,
    _es_peritaje,
    _es_servicio_obligatorio,
)
from app.models.vehiculo import EstadoVehiculo
from app.utils.rtm_reminders import _rtm_anual_habilitado_por_cierre


def test_edicion_acepta_el_servicio_y_no_lo_inventa_si_falta():
    from app.schemas.vehiculo import VehiculoEdicion

    base = {
        "placa": "RDP724",
        "tipo_vehiculo": "liviano_particular",
        "ano_modelo": 2011,
        "cliente_nombre": "ANDERSON MADRONERO",
        "cliente_tipo_documento": "CC",
        "cliente_documento": "1006998800",
        "cliente_telefono": "3001234567",
        "cliente_email": "anderson@example.com",
    }
    assert VehiculoEdicion(**base).servicio is None
    assert VehiculoEdicion(**base, servicio="peritaje").servicio == "peritaje"
    assert VehiculoEdicion(**base, servicio="rtm").servicio == "rtm"


def test_peritaje_no_es_la_palabra_del_tipo():
    assert _es_peritaje("peritaje") is True
    assert _es_peritaje("rtm") is False
    assert _es_servicio_obligatorio("liviano_particular") is True


def test_pagado_rtm_permite_peritaje_despues():
    existente = SimpleNamespace(
        estado=EstadoVehiculo.PAGADO,
        tipo_vehiculo="liviano_particular",
        servicio="rtm",
    )
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente,
            tipo_vehiculo_nuevo="liviano_particular",
            servicio_nuevo="peritaje",
        )
        is False
    )


def test_pagado_peritaje_permite_rtm_despues():
    existente = SimpleNamespace(
        estado=EstadoVehiculo.PAGADO,
        tipo_vehiculo="liviano_particular",
        servicio="peritaje",
    )
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente,
            tipo_vehiculo_nuevo="liviano_particular",
            servicio_nuevo="rtm",
        )
        is False
    )


def test_registrado_bloquea_el_segundo_tramite():
    existente = SimpleNamespace(
        estado=EstadoVehiculo.REGISTRADO,
        tipo_vehiculo="liviano_particular",
        servicio="peritaje",
    )
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente,
            tipo_vehiculo_nuevo="liviano_particular",
            servicio_nuevo="rtm",
        )
        is True
    )


def test_peritaje_no_abre_reinspeccion_aunque_la_clase_sea_liviano():
    origen = SimpleNamespace(
        tipo_vehiculo="liviano_particular",
        servicio="peritaje",
        fecha_registro=datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc),
        id="peritaje-1",
    )
    ctx = _build_reinspeccion_context_for_origen(
        None,  # type: ignore[arg-type]
        tenant_id=origen.id,  # type: ignore[arg-type]
        origen=origen,  # type: ignore[arg-type]
    )
    assert ctx["elegible"] is False


def test_informe_de_peritaje_no_se_trata_como_rtm_aprobada():
    vehiculo = SimpleNamespace(
        servicio="peritaje",
        tipo_vehiculo="liviano_particular",
        revision_cierre_resultado="informe",
        certificado_entregado_at=datetime(2026, 12, 3, 16, 0),
        estado=EstadoVehiculo.COMPLETADO,
    )
    assert _resolver_resultado_cierre_actual(vehiculo) is None
    assert _rtm_anual_habilitado_por_cierre(vehiculo) is False


def test_dos_rtm_pagadas_siguen_bloqueadas():
    existente = SimpleNamespace(
        estado=EstadoVehiculo.PAGADO,
        tipo_vehiculo="liviano_particular",
        servicio="rtm",
    )
    assert (
        _debe_bloquear_duplicidad_en_proceso(
            existente,
            tipo_vehiculo_nuevo="moto",
            servicio_nuevo="rtm",
        )
        is True
    )
