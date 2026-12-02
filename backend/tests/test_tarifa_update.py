"""Editar una tarifa no reescribe el precio si los montos no cambiaron."""
from decimal import Decimal
from types import SimpleNamespace

from app.api.v1.endpoints.tarifas import _pidio_cambiar_dinero
from app.schemas.tarifa import TarifaUpdate


def _tarifa(**kwargs):
    base = dict(
        valor_rtm=Decimal("272979.00"),
        valor_terceros_runt=Decimal("9000.00"),
        valor_terceros_sicov=Decimal("25402.00"),
        valor_terceros_bancarizacion=Decimal("1025.00"),
        valor_terceros_ansv=Decimal("5520.00"),
        valor_terceros=Decimal("60321.00"),
        valor_total=Decimal("333300.00"),
    )
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_desactivar_con_los_mismos_montos_no_reescribe_el_precio():
    tarifa = _tarifa()
    data = TarifaUpdate.model_validate(
        {
            "activa": False,
            "valor_rtm": "272979.00",
            "valor_terceros_runt": "9000.00",
            "valor_terceros_sicov": "25402.00",
            "valor_terceros_bancarizacion": "1025.00",
            "valor_terceros_ansv": "5520.00",
        }
    )
    assert _pidio_cambiar_dinero(data, tarifa) is False


def test_cambiar_el_anio_no_toca_el_precio():
    data = TarifaUpdate.model_validate({"ano_vigencia": 2019, "activa": True})
    assert "valor_rtm" not in data.model_fields_set
    assert _pidio_cambiar_dinero(data, _tarifa()) is False
    assert data.ano_vigencia == 2019


def test_sin_tope_deja_la_antiguedad_maxima_en_null():
    data = TarifaUpdate.model_validate({"antiguedad_max": None, "antiguedad_min": 0})
    assert "antiguedad_max" in data.model_fields_set
    assert data.antiguedad_max is None


def test_un_monto_distinto_si_reescribe_el_precio():
    data = TarifaUpdate.model_validate({"valor_terceros_runt": "10000.00"})
    assert _pidio_cambiar_dinero(data, _tarifa()) is True
