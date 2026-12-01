"""Nota 103: reemplazar, eliminar y volver al documento autorizado si falla."""
import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.services.payroll_adjust import capture_authorized, predecessor_block, restore_authorized
from app.services.payroll_emision import build_103


def _tenant():
    return SimpleNamespace(
        nombre="CDA Prueba",
        nombre_comercial="CDA Prueba",
        nit_cda="900000000",
        direccion_facturacion="Calle 1",
        factus_municipality_id=19001,
    )


def _emp():
    return SimpleNamespace(
        first_name="Ana",
        other_names=None,
        first_surname="Gomez",
        second_surname=None,
        document_type="CC",
        document_number="1020304050",
        contract_type="indefinido",
        entry_date=date(2026, 1, 1),
        salary=1_750_905,
        integral_salary=False,
        pay_period="mes",
        payment_method="efectivo",
        bank_name=None,
        account_type=None,
        account_number=None,
        address="Calle 2",
        risk_class=1,
    )


def _slip(**kwargs):
    data = dict(
        days_worked=30,
        days_touched=False,
        extra_diurna=Decimal("0"),
        extra_nocturna=Decimal("0"),
        extra_domingo=Decimal("2"),
        extra_diurna_pago=0,
        extra_nocturna_pago=0,
        extra_domingo_pago=15_000,
        incapacity_days=0,
        incapacidad=0,
        loan=0,
        libranza=0,
        sueldo=1_750_905,
        auxilio=249_095,
        salud=70_036,
        pension=70_036,
        solidaridad=0,
        solidaridad_pct=Decimal("0"),
        devengado=2_000_000,
        deducido=140_072,
        neto=1_859_928,
        primera_quincena=0,
        segunda_quincena=0,
        ibc=1_750_905,
        pila_total=0,
        prima_amount=0,
        cesantias_amount=0,
        intereses_amount=0,
        vacaciones_amount=0,
        vacaciones_days=None,
        vacaciones_start=None,
        vacaciones_end=None,
        cune="a" * 96,
        sequence_code="NDX000001",
        emision_id="NODE1",
        issued_on=date(2026, 11, 2),
        issued_time="10:15:00",
        issued_ambiente=2,
        issued_xml="102",
        dian_snapshot=None,
        accepted_accrued=None,
        accepted_deducted=None,
        accepted_net=None,
        status="aceptada",
        pending_adjust=False,
        adjust_kind=None,
        prior_cune=None,
    )
    data.update(kwargs)
    return SimpleNamespace(**data)


def _ready(monkeypatch):
    from app.core import config as cfg

    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_ID", "soft-id")
    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_PIN", "51423")
    monkeypatch.setattr(cfg.settings, "EMISION_TEST_EMPLOYER_NIT", "901285179")
    monkeypatch.setattr(cfg.settings, "EMISION_PREFIX", "NDX")


def test_103_reemplazar_lleva_predecesor_y_tipo_103(monkeypatch):
    _ready(monkeypatch)
    authorized = _slip()
    capture_authorized(authorized)
    corrected = _slip(extra_domingo=Decimal("3"), extra_domingo_pago=20_000, devengado=2_020_000, neto=1_879_928)
    predecessor = predecessor_block(
        authorized,
        _emp(),
        employer_nit="901285179",
        software_pin="51423",
        prefix="NDX",
    )
    payload = build_103(
        tenant=_tenant(),
        emp=_emp(),
        slip=corrected,
        year=2026,
        month=10,
        consecutive=12,
        mode="test",
        kind="reemplazar",
        predecessor=predecessor,
    )
    assert payload["type"] == "103"
    assert payload["payroll"]["tipo_nota"] == 1
    ajuste = payload["payroll"]["ajuste"]
    assert ajuste["informacion_general"]["tipo_xml"] == "103"
    assert ajuste["predecesor"]["cune"] == "a" * 96
    assert ajuste["predecesor"]["prefijo"] == "NDX"
    assert ajuste["predecesor"]["consecutivo"] == "000001"
    assert ajuste["predecesor"]["tipo_xml"] == "102"
    assert ajuste["predecesor"]["devengados_total"] == "2000000"
    assert "codigo_trabajador" not in ajuste["numero_secuencia_xml"]
    assert ajuste["numero_secuencia_xml"]["consecutivo"] == "000012"
    assert ajuste["devengados_total"] == 2_020_000.0
    assert "trabajador" in ajuste


def test_103_eliminar_no_lleva_trabajador_ni_devengados(monkeypatch):
    _ready(monkeypatch)
    authorized = _slip()
    capture_authorized(authorized)
    predecessor = predecessor_block(
        authorized,
        _emp(),
        employer_nit="901285179",
        software_pin="51423",
        prefix="NDX",
    )
    payload = build_103(
        tenant=_tenant(),
        emp=_emp(),
        slip=authorized,
        year=2026,
        month=10,
        consecutive=13,
        mode="test",
        kind="eliminar",
        predecessor=predecessor,
    )
    ajuste = payload["payroll"]["ajuste"]
    assert payload["payroll"]["tipo_nota"] == 2
    assert ajuste["informacion_general"]["tipo_xml"] == "103"
    assert ajuste["predecesor"]["cune"] == "a" * 96
    assert "codigo_trabajador" not in ajuste["numero_secuencia_xml"]
    for key in ("trabajador", "periodo", "pago", "devengados", "deducciones", "devengados_total"):
        assert key not in ajuste


def test_si_la_nota_falla_vuelve_el_documento_autorizado():
    slip = _slip()
    capture_authorized(slip)
    original = json.loads(slip.dian_snapshot)
    slip.extra_domingo = Decimal("8")
    slip.devengado = 9_999_999
    slip.neto = 9_000_000
    slip.cune = "b" * 96
    slip.sequence_code = "NDX000099"
    slip.status = "enviada"
    slip.pending_adjust = True
    slip.adjust_kind = "reemplazar"
    assert restore_authorized(slip)
    assert slip.cune == original["cune"]
    assert slip.sequence_code == "NDX000001"
    assert slip.devengado == 2_000_000
    assert slip.extra_domingo == Decimal("2")
    assert slip.status == "aceptada"
    assert slip.pending_adjust is False
    assert slip.adjust_kind is None
