"""Motor interno SARLAFT y cobertura de listas nacionales (sin BD)."""
from app.integrations.coresoft_sarlaft import _summarize_antecedentes
from app.utils.sarlaft_lugar import humanize_lugar_colombia
from app.services.sarlaft_hits import (
    build_stored_hits,
    cash_amount_for_sarlaft,
    classify_combined_risk,
    colombia_coverage_from_national,
    consulted_list_rows,
    manual_consult_concept,
    national_hit_count,
    national_status_label,
    national_unavailable_labels,
    resolve_batch_subject_type,
    risk_from_engine_alerts,
    risk_from_national_sources,
    source_coverage_from_hits,
    subject_type_from_doc,
    upgrade_risk_level,
    usable_doc_number,
)
from app.services.sarlaft_internal_alert_engine import (
    _collect_docs,
    _human_message,
    _normalize_document_number,
)


def test_normaliza_documento_quita_puntos_y_espacios():
    assert _normalize_document_number("1.234.567-8") == "12345678"
    assert _normalize_document_number(" cc 98 765 ") == "CC98765"
    assert _collect_docs("1.111", ["1111", "2222", ""]) == ["1111", "2222"]


def test_mensaje_humano_frecuencia_y_efectivo():
    freq = _human_message(
        "FREQ_EXCESIVA",
        metrics={"total_ops": 4, "distinct_placas": 4, "window_days": 365},
    )
    assert "4 trámites" in freq
    assert "4 placas" in freq
    cash = _human_message(
        "USO_INTENSIVO_EFECTIVO",
        metrics={"cash_ops": 4, "total_ops": 5, "cash_ratio": 0.8, "window_days": 365},
    )
    assert "4 de 5" in cash
    umbral = _human_message(
        "EFECTIVO_UMBRAL",
        metrics={"cash_amount_cop": "12000000", "cash_threshold_cop": "10000000"},
    )
    assert "12000000" in umbral


def test_cobertura_colombia_exige_tres_fuentes_nacionales():
    stored = build_stored_hits(
        opensanctions=[
            {"properties": {"sourceUrl": ["https://ofac.treasury.gov/x"]}},
        ],
        national={
            "policia": {"status": "clean", "hit": False},
            "procuraduria": {"status": "clean", "hit": False},
            "contraloria": {"status": "clean", "hit": False},
        },
    )
    labels, coverage = source_coverage_from_hits(stored)
    assert coverage["colombia"] is True
    assert coverage["ofac"] is True
    assert any("Policía" in item for item in labels)


def test_cobertura_colombia_falsa_si_una_fuente_cayo():
    stored = build_stored_hits(
        opensanctions=[],
        national={
            "policia": {"status": "clean", "hit": False},
            "procuraduria": {"status": "error_fuente", "hit": False, "mensaje": "timeout"},
            "contraloria": {"status": "clean", "hit": False},
        },
    )
    _, coverage = source_coverage_from_hits(stored)
    assert coverage["colombia"] is False
    assert colombia_coverage_from_national(stored["national"]) is False
    assert national_hit_count(stored["national"]) == 0


def test_hit_nacional_cuenta_y_no_se_confunde_con_error():
    sources = {
        "policia": {"status": "hit", "hit": True, "mensaje": "Registra antecedentes"},
        "procuraduria": {"status": "error_fuente", "hit": False, "mensaje": "caída"},
        "contraloria": {"status": "clean", "hit": False},
    }
    assert national_hit_count(sources) == 1
    assert "COINCIDENCIA" in national_status_label(sources["policia"])
    assert "FUENTE NO DISPONIBLE" in national_status_label(sources["procuraduria"])
    assert "SIN COINCIDENCIAS" in national_status_label(sources["contraloria"])


def test_mapper_coresoft_no_inventa_limpio_si_falla_el_flag():
    clean = _summarize_antecedentes(
        fuente="policia",
        raw={"success": True, "resultado": {"tiene_antecedentes": False, "mensaje": "No registra antecedentes"}},
    )
    assert clean["status"] == "clean"
    assert clean["hit"] is False
    hit = _summarize_antecedentes(
        fuente="procuraduria",
        raw={"success": True, "resultado": {"tiene_antecedentes": True, "mensaje": "Registra antecedentes"}},
    )
    assert hit["status"] == "hit"
    assert hit["hit"] is True


def test_semaforo_nunca_baja_y_combina_fuentes():
    assert upgrade_risk_level("rojo", "verde") == "rojo"
    assert risk_from_engine_alerts([{"alert_level": "critica"}]) == "rojo"
    assert risk_from_engine_alerts([{"alert_level": "media"}]) == "amarillo"
    assert classify_combined_risk(os_risk_level="verde", engine_alerts=[{"alert_level": "media"}]) == "amarillo"
    assert classify_combined_risk(
        os_risk_level="verde",
        national_sources={"policia": {"status": "hit", "hit": True}},
    ) == "rojo"
    assert classify_combined_risk(
        os_risk_level="verde",
        national_sources={"policia": {"status": "error_fuente", "hit": False}},
    ) == "verde"


def test_legacy_hits_json_lista_sigue_leyendo_ofac():
    labels, coverage = source_coverage_from_hits(
        [{"properties": {"sourceUrl": ["https://sanctionssearch.ofac.treas.gov/"]}}]
    )
    assert coverage["ofac"] is True
    assert coverage["colombia"] is False
    assert "OFAC" in labels


def test_concepto_consulta_manual_semaforo():
    favorable, _, vinc = manual_consult_concept("verde", {"onu": False, "ofac": False})
    assert favorable == "FAVORABLE"
    assert vinc is False
    ddi, _, _ = manual_consult_concept("amarillo", {})
    assert ddi == "REQUIERE DDI"
    nacional, _, vinc_n = manual_consult_concept("rojo", {"onu": False, "ofac": False})
    assert nacional == "RECHAZADO / DDI"
    assert vinc_n is False
    escala, accion, vinc_v = manual_consult_concept("rojo", {"ofac": True})
    assert escala == "RECHAZADO / ESCALAR"
    assert "SIREL" in accion
    assert vinc_v is True


def test_fuente_caida_no_es_hallazgo_ni_ddi():
    sources = {
        "policia": {"status": "omitido", "hit": False},
        "procuraduria": {"status": "error_fuente", "hit": False, "mensaje": "timeout"},
        "contraloria": {"status": "clean", "hit": False},
    }
    assert risk_from_national_sources(sources) == "verde"
    assert national_unavailable_labels(sources) == ["Procuraduría"]
    concept, action, vinc = manual_consult_concept("verde", {}, unavailable=["Procuraduría"])
    assert concept == "FAVORABLE"
    assert vinc is False
    assert "no es un hallazgo" in action.lower()
    stored = build_stored_hits(opensanctions=[], national=sources)
    rows = consulted_list_rows(stored)
    labels = [r["label"] for r in rows]
    assert "OFAC" in labels
    assert "ONU" in labels
    assert "Listas europeas" in labels
    assert "Procuraduría" in labels
    assert "Contraloría" in labels
    assert "Policía Nacional" not in labels


def test_url_verificacion_certificado_salta_localhost_y_ngrok(monkeypatch):
    from app.api.v1.endpoints import sarlaft as ep

    monkeypatch.setattr(ep.settings, "FRONTEND_URL", "http://localhost:5173")
    monkeypatch.setattr(ep.settings, "BACKEND_PUBLIC_BASE_URL", "https://abc.ngrok-free.app")
    url = ep._public_certificate_verify_url("cda-quitamelsueno", "SAR-X")
    assert url.startswith("https://www.cdasoft.com/sarlaft/verificar/")
    assert "localhost" not in url
    assert "ngrok" not in url


def test_certificado_pdf_usa_nombres_colombianos_y_ciudad():
    from datetime import datetime
    from app.utils.sarlaft_certificate_pdf import CERT_LIST_LABELS, build_sarlaft_manual_certificate_pdf

    assert CERT_LIST_LABELS["ofac"] == "OFAC (Clinton)"
    assert CERT_LIST_LABELS["onu"] == "ONU (sanciones)"
    assert "boletín de responsables" in CERT_LIST_LABELS["contraloria"]
    assert humanize_lugar_colombia("24409103000", ciudad="MANIZALES/CALDAS") == "MANIZALES/CALDAS"

    buf = build_sarlaft_manual_certificate_pdf(
        tenant_nombre="CDA QUITAMELSUEÑO",
        tenant_nit="186351852-1",
        tenant_logo_url=None,
        certificate_code="SAR-TEST",
        verification_url="https://www.cdasoft.com/sarlaft/verificar/cda-quitamelsueno/SAR-TEST",
        manual_check_id="abc",
        fecha_consulta=datetime(2026, 11, 28, 19, 16, 24),
        fecha_emision=datetime(2026, 11, 29, 0, 46, 0),
        full_name="LINA MARIA ORTIZ BERMUDEZ",
        subject_type="natural",
        doc_type="CC",
        doc_number="1059695964",
        email=None,
        phone=None,
        economic_activity=None,
        legal_representative=None,
        dataset="sanctions",
        algorithm="best",
        risk_level="verde",
        risk_score=0,
        hits_count=0,
        source_urls=[],
        national_sources={
            "policia": {"status": "clean", "hit": False, "mensaje": "Sin asuntos"},
            "procuraduria": {"status": "clean", "hit": False},
            "contraloria": {"status": "clean", "hit": False},
        },
        identity_snapshot={
            "fecha_nacimiento": "1985-11-15",
            "fecha_expedicion": "2005-01-25",
            "lugar_expedicion": "24409103000",
            "lugar_nacimiento": "24409103000",
            "ciudad": "MANIZALES/CALDAS",
        },
        hits_json=None,
        performed_by_name="Oficial",
        performed_by_role="oficial_cumplimiento",
    )
    assert len(buf.getvalue()) > 1000


def test_nit_es_persona_juridica_en_caja():
    assert subject_type_from_doc("NIT") == "juridica"
    assert subject_type_from_doc("nit") == "juridica"
    assert subject_type_from_doc("CC") == "natural"
    assert subject_type_from_doc(None) == "natural"


def test_mixto_solo_cuenta_efectivo_en_motor():
    assert cash_amount_for_sarlaft("efectivo", 500000) == 500000
    assert cash_amount_for_sarlaft("tarjeta_debito", 500000) == 0
    assert cash_amount_for_sarlaft("transferencia", 500000) == 0
    assert cash_amount_for_sarlaft("mixto", 500000, {"efectivo": 120000, "tarjeta_debito": 380000}) == 120000
    assert cash_amount_for_sarlaft("mixto", 500000, {"tarjeta_credito": 500000}) == 0
    assert cash_amount_for_sarlaft("mixto", 500000, None) == 0


def test_lote_csv_acepta_utf7_de_excel():
    from app.utils.sarlaft_batch_csv import parse_sarlaft_batch_csv

    raw = (
        "subject+AF8-type,full+AF8-name,doc+AF8-type,doc+AF8-number,email,phone\r\n"
        "natural,LUZ AIDA VIDAL TROCHEZ ,CC,48575398,montillalondono+AEA-gmail.com,3235492939\r\n"
        "natural,LE+ANM-NIDAS QUITUMBO,CC,1123202970,a+AEA-b.com,3001111111\r\n"
    ).encode("ascii")
    rows, err = parse_sarlaft_batch_csv(raw)
    assert err is None
    assert len(rows) == 2
    assert rows[0]["subject_type"] == "natural"
    assert rows[0]["doc_number"] == "48575398"
    assert rows[0]["email"] == "montillalondono@gmail.com"
    assert rows[1]["full_name"].startswith("LE")


def test_lote_csv_acepta_punto_y_coma_y_encabezados_en_espanol():
    from app.utils.sarlaft_batch_csv import parse_sarlaft_batch_csv

    raw = (
        "tipo_sujeto;nombre;tipo_documento;documento;correo;telefono\n"
        "natural;ANA PEREZ;CC;12345678;ana@cda.com;3001234567\n"
    ).encode("utf-8")
    rows, err = parse_sarlaft_batch_csv(raw)
    assert err is None
    assert rows[0]["full_name"] == "ANA PEREZ"
    assert rows[0]["doc_type"] == "CC"


def test_lote_csv_mensaje_claro_si_faltan_columnas():
    from app.utils.sarlaft_batch_csv import parse_sarlaft_batch_csv

    rows, err = parse_sarlaft_batch_csv(b"nombre,cedula\nANA,123\n")
    assert rows == []
    assert err and "Se esperaba" in err
    assert "nombre" in err and "cedula" in err


def test_nit_en_lote_gana_sobre_tipo_natural():
    assert resolve_batch_subject_type("natural", "NIT") == "juridica"
    assert resolve_batch_subject_type("juridica", "CC") == "juridica"
    assert resolve_batch_subject_type("natural", "CC") == "natural"
    assert resolve_batch_subject_type(None, None) == "natural"
    assert usable_doc_number("N/D") == ""
    assert usable_doc_number("  ") == ""
    assert usable_doc_number("48575398") == "48575398"
    from app.utils.sarlaft_batch_csv import parse_sarlaft_batch_csv

    raw = (
        "subject_type,full_name,doc_type,doc_number,email,phone\n"
        "natural,EMPRESA SAS,NIT,900123456,a@b.com,6011234567\n"
    ).encode("utf-8")
    rows, err = parse_sarlaft_batch_csv(raw)
    assert err is None
    assert rows[0]["subject_type"] == "juridica"


def test_lugar_nacimiento_codigo_coresoft_usa_ciudad():
    assert humanize_lugar_colombia("24431079000", ciudad="PALMIRA") == "PALMIRA"
    assert humanize_lugar_colombia("PALMIRA", ciudad="CALI") == "PALMIRA"
    assert humanize_lugar_colombia("24431079000", ciudad=None) is None
    assert humanize_lugar_colombia("24431079000", ciudad="76520") is None
