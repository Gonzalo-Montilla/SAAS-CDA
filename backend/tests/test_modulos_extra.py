"""Módulos sumados al rol: no cambian el oficio y no abren lo que el rol ya tiene."""
import pytest
from fastapi import HTTPException

from app.core.modulos_extra import (
    caja_extra_exige_sedes,
    modulos_sumados,
    normalizar_modulos_extra,
    reporte_extra_limita_sede,
    rol_ya_tiene_modulo,
)
from app.models.usuario import RolEnum


def test_el_rol_conserva_lo_que_ya_abre():
    assert rol_ya_tiene_modulo(RolEnum.INSPECTOR, "recepcion") is True
    assert rol_ya_tiene_modulo(RolEnum.INSPECTOR, "caja") is False
    assert rol_ya_tiene_modulo(RolEnum.CAJERO, "caja") is True
    assert rol_ya_tiene_modulo(RolEnum.CAJERO, "reportes") is False
    assert rol_ya_tiene_modulo(RolEnum.CONTADOR, "reportes") is True
    assert rol_ya_tiene_modulo(RolEnum.CONTADOR, "caja") is False
    assert rol_ya_tiene_modulo(RolEnum.GERENTE, "agendamiento") is True
    assert rol_ya_tiene_modulo("oficial_cumplimiento", "calidad") is False


def test_normal_no_guarda_nada():
    assert normalizar_modulos_extra(RolEnum.CAJERO, None) == []
    assert normalizar_modulos_extra(RolEnum.CAJERO, []) == []


def test_se_descarta_el_modulo_que_el_rol_ya_tiene_y_se_queda_el_nuevo():
    assert normalizar_modulos_extra(RolEnum.CAJERO, ["caja", "reportes", "reportes"]) == ["reportes"]
    assert normalizar_modulos_extra(RolEnum.INSPECTOR, ["recepcion", "calidad", "caja"]) == ["caja"]
    assert normalizar_modulos_extra(RolEnum.CONTADOR, ["Recepcion", "reportes"]) == ["recepcion"]


def test_modulo_desconocido_no_pasa():
    with pytest.raises(HTTPException) as exc:
        normalizar_modulos_extra(RolEnum.CAJERO, ["nomina"])
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException):
        normalizar_modulos_extra(RolEnum.GERENTE, ["organizacion"])


def test_caja_en_rol_de_marca_pide_sede_y_el_gerente_no():
    assert caja_extra_exige_sedes(RolEnum.CONTADOR, ["caja"]) is True
    assert caja_extra_exige_sedes(RolEnum.OFICIAL_CUMPLIMIENTO, ["caja", "recepcion"]) is True
    assert caja_extra_exige_sedes(RolEnum.CONTADOR, ["recepcion"]) is False
    assert caja_extra_exige_sedes(RolEnum.GERENTE, ["caja"]) is False
    assert caja_extra_exige_sedes(RolEnum.CAJERO, []) is False


def test_reportes_extra_no_abre_el_consolidado_de_la_marca():
    assert reporte_extra_limita_sede(RolEnum.INSPECTOR) is True
    assert reporte_extra_limita_sede(RolEnum.CAJERO) is True
    assert reporte_extra_limita_sede(RolEnum.CONTADOR) is False
    assert reporte_extra_limita_sede(RolEnum.GERENTE) is False
    assert reporte_extra_limita_sede(RolEnum.ADMINISTRADOR) is False


def test_la_ficha_no_repite_lo_que_el_rol_ya_abre():
    assert modulos_sumados(RolEnum.CAJERO, ["caja", "reportes"]) == ["reportes"]
    assert modulos_sumados(RolEnum.CONTADOR, []) == []
