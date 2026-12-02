import base64

from app.integrations.emision_payroll import (
    extract_cune,
    extract_generation,
    extract_status_message,
    is_accepted,
    is_rejected,
)
from app.utils.payroll_qr import cune_catalog_url

CUNE = "0e5acc8dd5a52f554e36c4be62208f1136654c9726371e2e5b906e821455dda419b8c8f211b94c3ed7cec3576afe5985"


def test_extract_cune_nested_dian_response():
    body = {
        "data": {
            "id": "TEST1340517",
            "signed_xml_key": CUNE,
            "status": 1,
        },
        "dianResponse": {
            "responseDian": {
                "Envelope": {
                    "Body": {
                        "GetStatusResponse": {
                            "GetStatusResult": {
                                "IsValid": "true",
                                "StatusCode": "00",
                                "StatusMessage": "La Nomina Individual NDX-1, ha sido autorizada.",
                                "XmlDocumentKey": CUNE,
                            }
                        }
                    }
                }
            }
        },
    }
    assert extract_cune(body) == CUNE
    assert is_accepted(body) is True
    assert "autorizada" in (extract_status_message(body) or "").lower()


def test_cune_con_rechazo_no_cuenta_como_autorizado():
    body = {
        "data": {"id": "TEST1340882", "signed_xml_key": CUNE, "status": 2, "xml_type": 103},
        "dianResponse": {
            "responseDian": {
                "Envelope": {
                    "Body": {
                        "GetStatusResponse": {
                            "GetStatusResult": {
                                "IsValid": "false",
                                "StatusCode": "99",
                                "StatusMessage": "Documento con errores en campos mandatorios.",
                                "XmlDocumentKey": CUNE,
                            }
                        }
                    }
                }
            }
        },
    }
    assert extract_cune(body) == CUNE
    assert is_accepted(body) is False
    assert is_rejected(body) is True


def test_extract_cune_ignores_nil_key():
    body = {
        "data": {"id": "TEST1"},
        "dianResponse": {
            "XmlDocumentKey": {"_attributes": {"nil": "true"}},
        },
    }
    assert extract_cune(body) is None


def test_la_nota_cita_el_uuid_de_la_dian_y_no_el_cune_del_xml():
    payroll = "c4" + ("29" * 47)
    package = "0e" + ("5a" * 47)
    xml = f'<InformacionGeneral TipoXML="102" CUNE="{payroll}" FechaGen="2026-11-30" HoraGen="19:27:21-05:00"/>'
    body = {
        "data": {
            "signed_xml_key": package,
            "xml_base64_bytes": base64.b64encode(xml.encode()).decode(),
            "status": 1,
        }
    }
    assert extract_cune(body) == package


def test_la_hora_se_lee_del_xml_cuando_el_json_no_la_trae():
    xml = (
        '<InformacionGeneral FechaGen="2026-11-30" HoraGen="19:38:12-05:00" TipoXML="102"/>'
    )
    body = {"data": {"status": 1, "xml_base64_bytes": base64.b64encode(xml.encode()).decode()}}
    assert extract_generation(body) == ("2026-11-30", "19:38:12")


def test_cune_catalog_url_habilitacion():
    url = cune_catalog_url(CUNE, ambiente=2)
    assert "catalogo-vpfe-hab.dian.gov.co" in url
    assert CUNE in url
    prod = cune_catalog_url(CUNE, ambiente=1)
    assert "catalogovpfe.dian.gov.co" in prod
