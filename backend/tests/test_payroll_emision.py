from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.services.payroll_emision import build_102


def _tenant():
    return SimpleNamespace(
        nombre="CDA Prueba",
        nombre_comercial="CDA Prueba",
        nit_cda="900000000",
        direccion_facturacion="Calle 1",
        factus_municipality_id=19001,
    )


def _emp(**kwargs):
    data = dict(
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
    data.update(kwargs)
    return SimpleNamespace(**data)


def _slip(**kwargs):
    data = dict(
        days_worked=30,
        sueldo=1_750_905,
        auxilio=249_095,
        extra_diurna=Decimal("0"),
        extra_nocturna=Decimal("0"),
        extra_domingo=Decimal("0"),
        extra_diurna_pago=0,
        extra_nocturna_pago=0,
        extra_domingo_pago=0,
        incapacidad=0,
        salud=70_036,
        pension=70_036,
        solidaridad=0,
        solidaridad_pct=Decimal("0"),
        loan=0,
        libranza=0,
        prima_amount=0,
        cesantias_amount=0,
        intereses_amount=0,
        vacaciones_amount=0,
        vacaciones_days=None,
        vacaciones_start=None,
        vacaciones_end=None,
        devengado=2_000_000,
        deducido=140_072,
        neto=1_859_928,
    )
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_102_pruebas_usa_nit_nodexum(monkeypatch):
    from app.core import config as cfg

    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_ID", "soft-id")
    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_PIN", "51423")
    monkeypatch.setattr(cfg.settings, "EMISION_TEST_EMPLOYER_NIT", "901285179")
    monkeypatch.setattr(cfg.settings, "EMISION_TEST_EMPLOYER_DV", "0")
    payload = build_102(
        tenant=_tenant(),
        emp=_emp(),
        slip=_slip(),
        year=2026,
        month=11,
        consecutive=1,
        mode="test",
    )
    assert payload["type"] == "102"
    payroll = payload["payroll"]
    assert payroll["empleador"]["nit"] == "901285179"
    assert payroll["informacion_general"]["ambiente"] == 2
    assert payroll["informacion_general"]["tipo_xml"] == "102"
    assert payroll["proveedor_xml"]["software_id"] == "soft-id"
    assert payroll["devengados"]["transporte"][0]["auxilio"] == 249095.0
    assert payroll["trabajador"]["tipo_documento"] == "13"
    assert payroll["trabajador"]["tipo_contrato"] == "2"
    assert "heds" not in payroll["devengados"]
    assert payroll["numero_secuencia_xml"]["consecutivo"] == "000001"
    assert payroll["lugar_generacion_xml"]["municipio"] == "11001"
    assert payroll["empleador"]["municipio"] == "11001"
    assert payroll["trabajador"]["municipio_trabajo"] == "11001"
    hora = payroll["informacion_general"]["hora_gen"]
    assert hora.count(":") == 2 and len(hora) == 8
    assert "-" not in hora


def test_dominical_de_2026_sale_al_90_y_el_auxilio_en_lista(monkeypatch):
    from app.core import config as cfg

    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_ID", "soft-id")
    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_PIN", "51423")
    payload = build_102(
        tenant=_tenant(),
        emp=_emp(),
        slip=_slip(extra_domingo=Decimal("1"), extra_domingo_pago=15_842),
        year=2026,
        month=10,
        consecutive=3,
        mode="test",
    )
    dev = payload["payroll"]["devengados"]
    assert dev["transporte"][0] == {"auxilio": 249095.0}
    assert dev["heddfs"] == [{"cantidad": 1.0, "porcentaje": 90, "pago": 15842.0}]


def test_102_no_usa_id_factus_como_divipola(monkeypatch):
    from app.core import config as cfg
    from app.services.payroll_emision import _municipio

    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_ID", "soft-id")
    monkeypatch.setattr(cfg.settings, "EMISION_SOFTWARE_PIN", "51423")
    tenant = _tenant()
    tenant.factus_municipality_id = 1097
    assert _municipio(tenant, "test") == "11001"
    assert _municipio(tenant, "production") == "11001"
    tenant.factus_municipality_id = 19001
    assert _municipio(tenant, "production") == "19001"
    payload = build_102(
        tenant=tenant,
        emp=_emp(),
        slip=_slip(),
        year=2026,
        month=10,
        consecutive=2,
        mode="test",
    )
    assert payload["payroll"]["lugar_generacion_xml"]["municipio"] == "11001"


def test_102_manual_no_arma():
    try:
        build_102(
            tenant=_tenant(),
            emp=_emp(),
            slip=_slip(),
            year=2026,
            month=11,
            consecutive=1,
            mode="manual",
        )
    except ValueError as exc:
        assert "manual" in str(exc).lower()
    else:
        raise AssertionError("debía rechazar modo manual")
