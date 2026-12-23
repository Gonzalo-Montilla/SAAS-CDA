from io import BytesIO

from PyPDF2 import PdfReader

from app.services.formato_prerevision_legal import (
    aplicar_marcadores,
    capturar_textos_legales,
    normalizar_texto_legal,
    textos_legales_para_pdf,
)
from app.utils.recepcion_formato_extra_pdf import generar_recepcion_formato_extra_pdf


class _Tenant:
    nombre = "CDA TECNIYA ALAMOS LTDA"
    nombre_comercial = "CDA TECNIYA ALAMOS LTDA"
    nit_cda = "900000000-1"
    celular = "2245607"
    correo_electronico = "serviciocliente@cdatecniya.com"
    formato_prerevision_condiciones = "Condicion propia de {{nombre_cda}} NIT {{nit}}."
    formato_prerevision_politica_datos = "Politica propia. Contacto {{telefono}} {{correo}}."


def _pdf_texto(**kwargs) -> str:
    pdf = generar_recepcion_formato_extra_pdf(
        tenant_nombre="CDA TECNIYA ALAMOS LTDA",
        tenant_nit="900000000-1",
        tenant_logo_url=None,
        tenant_color_primario=None,
        tenant_color_secundario=None,
        placa="ABC123",
        tipo_vehiculo="liviano_particular",
        cliente_nombre="CLIENTE",
        cliente_documento="123",
        cliente_telefono=None,
        cliente_email=None,
        fecha_registro=None,
        formato_extra={"autorizaciones_datos": {}},
        **kwargs,
    )
    assert pdf.startswith(b"%PDF")
    return "\n".join((page.extract_text() or "") for page in PdfReader(BytesIO(pdf)).pages)


def test_normalizar_quita_html_y_rechaza_texto_largo():
    assert normalizar_texto_legal("  Hola <b>CDA</b>  ", campo="condiciones") == "Hola CDA"
    assert normalizar_texto_legal("peso < 3500 kg y alcance > 3.500", campo="condiciones") == (
        "peso < 3500 kg y alcance > 3.500"
    )
    assert "alerta" not in normalizar_texto_legal("Antes <script>alerta</script> despues", campo="condiciones")
    try:
        normalizar_texto_legal("x" * 20001, campo="condiciones")
        raise AssertionError("debía rechazar el texto largo")
    except ValueError as exc:
        assert "20000" in str(exc)


def test_marcadores_usan_datos_del_tenant():
    texto = aplicar_marcadores("{{nombre_cda}} / {{nit}} / {{telefono}} / {{correo}}", _Tenant())
    assert texto == "CDA TECNIYA ALAMOS LTDA / 900000000-1 / 2245607 / serviciocliente@cdatecniya.com"


def test_captura_congela_el_texto_y_la_edicion_no_lo_cambia():
    capturado = capturar_textos_legales({"placa": "ABC123"}, _Tenant())
    assert capturado["texto_legal_capturado"] is True
    assert "CDA TECNIYA ALAMOS LTDA" in capturado["condiciones_contractuales_texto"]
    assert "2245607" in capturado["politica_datos_texto"]

    tenant_nuevo = _Tenant()
    tenant_nuevo.formato_prerevision_condiciones = "Texto cambiado despues"
    tenant_nuevo.formato_prerevision_politica_datos = "Politica cambiada despues"
    editado = capturar_textos_legales(
        {"placa": "ABC123", "condiciones_contractuales_texto": "intento del navegador"},
        tenant_nuevo,
        previo=capturado,
    )
    assert editado["condiciones_contractuales_texto"] == capturado["condiciones_contractuales_texto"]
    assert editado["politica_datos_texto"] == capturado["politica_datos_texto"]


def test_vehiculo_historico_sin_copia_sigue_en_texto_generico():
    condiciones, politica = textos_legales_para_pdf({"placa": "ABC123"}, _Tenant())
    assert condiciones is None
    assert politica is None


def test_edicion_historica_no_estampa_textos_nuevos():
    historico = {"placa": "ABC123", "autorizaciones_datos": {}}
    editado = capturar_textos_legales(
        {"placa": "ABC123", "autorizaciones_datos": {}},
        _Tenant(),
        previo=historico,
    )
    assert editado["texto_legal_capturado"] is True
    assert editado["condiciones_contractuales_texto"] == ""
    assert editado["politica_datos_texto"] == ""
    condiciones, politica = textos_legales_para_pdf(editado, _Tenant())
    assert condiciones is None
    assert politica is None


def test_pdf_generico_conserva_aceptacion_y_constancia():
    texto = _pdf_texto()
    assert "CONDICIONES CONTRACTUALES" in texto
    assert "quince (15) dias calendario" in texto
    assert "Acepto los lineamientos y condiciones contractuales" in texto
    assert "CONSTANCIA DE ACEPTACION ELECTRONICA" in texto
    assert "PROTECCION DE DATOS PERSONALES" not in texto
    assert "Condicion propia" not in texto


def test_pdf_propio_reemplaza_condiciones_y_agrega_politica():
    texto = _pdf_texto(
        condiciones_contractuales="Texto contractual propio de Tecniya.",
        politica_datos="Politica de datos propia de Tecniya.",
    )
    assert "Texto contractual propio de Tecniya." in texto
    assert "Politica de datos propia de Tecniya." in texto
    assert "PROTECCION DE DATOS PERSONALES" in texto
    assert "quince (15) dias calendario" not in texto
    assert "Acepto los lineamientos y condiciones contractuales" in texto
    assert "Acuso recibo de mi vehiculo" in texto
    assert "CONSTANCIA DE ACEPTACION ELECTRONICA" in texto
    assert "CENTRO DE DIAGNOSTICO AUTOMOTOR" not in texto
