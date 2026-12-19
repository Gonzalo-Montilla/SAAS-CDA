"""Contrato de licencia: texto diligenciado, PDF y cuerpo del correo. Sin correo real."""
from datetime import datetime, timezone

from app.services.licencia_correo import (
    asunto_licencia,
    pdf_contrato,
    texto_contrato,
    texto_sedes,
    texto_valor,
    texto_vigencia,
)
from app.utils.email import generar_email_licencia_cdasoft


def test_sedes_describen_incluidas_y_adicional():
    assert texto_sedes(1, 0) == "1 (sede principal)"
    assert texto_sedes(2, 0) == "2 (sede principal + 1 sede anexa incluidas)"
    assert texto_sedes(3, 1) == "3 (sede principal + 1 sede anexa incluidas; 1 sede adicional)"
    assert texto_sedes(4, 2) == "4 (sede principal + 1 sede anexa incluidas; 2 sedes adicionales)"


def test_vigencia_de_90_dias_en_el_ejemplo():
    inicio = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
    fin = datetime(2027, 3, 10, 15, 0, tzinfo=timezone.utc)
    assert texto_vigencia(inicio, fin, 90) == "10 de diciembre de 2026 al 10 de marzo de 2027 (90 días)"


def test_valor_desglosa_iva():
    assert texto_valor(700000, 133000, 833000) == "$700.000 + IVA 19 % ($133.000) = $833.000"


def test_contrato_queda_diligenciado_con_el_cda():
    inicio = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
    fin = datetime(2027, 3, 10, 15, 0, tzinfo=timezone.utc)
    texto = texto_contrato(
        razon_social="CDA Los Pinos",
        nit="900123456-1",
        correo="maria@lospinos.com",
        representante="María López",
        direccion="Calle 10",
        plan="Básico",
        duracion_dias=90,
        inicio=inicio,
        fin=fin,
        sedes=3,
        sedes_adicionales=1,
        precio_base=450000,
        precio_sede_adicional=250000,
        subtotal=700000,
        iva=133000,
        total=833000,
        fecha_envio=inicio,
    )
    assert "CDA Los Pinos" in texto
    assert "900123456-1" in texto
    assert "María López" in texto
    assert "1 sede adicional" in texto
    assert "$833.000" in texto
    assert "{razon_social}" not in texto
    pdf = pdf_contrato(texto)
    assert pdf.startswith(b"%PDF")
    from PyPDF2 import PdfReader
    from io import BytesIO

    extraido = "\n".join((p.extract_text() or "") for p in PdfReader(BytesIO(pdf)).pages)
    assert "900123456-1" in extraido
    assert "CDA Los Pinos" in extraido
    assert "Aceptación: pago y activación" in extraido
    assert extraido.index("EL PROVEEDOR no adquiere") < extraido.index("Aceptación: pago y activación")


def test_cuerpo_de_primera_licencia_y_de_renovacion():
    primera = generar_email_licencia_cdasoft(
        nombre_saludo="María López",
        nombre_cda="CDA Los Pinos",
        plan="Básico",
        vigencia="10 de diciembre de 2026 al 10 de marzo de 2027 (90 días)",
        sedes="3 (sede principal + 1 sede anexa incluidas; 1 sede adicional)",
        valor="$700.000 + IVA 19 % ($133.000) = $833.000",
        es_primera=True,
        incluye_recibo=False,
    )
    assert "bienvenida a CDASOFT" in primera
    assert "factura electrónica se enviará por separado" in primera
    assert "fue renovada" not in primera

    renovacion = generar_email_licencia_cdasoft(
        nombre_saludo="María López",
        nombre_cda="CDA Los Pinos",
        plan="Básico",
        vigencia="10 de diciembre de 2026 al 10 de marzo de 2027 (90 días)",
        sedes="3 (sede principal + 1 sede anexa incluidas; 1 sede adicional)",
        valor="$700.000 + IVA 19 % ($133.000) = $833.000",
        es_primera=False,
        incluye_recibo=True,
    )
    assert "fue renovada y sigue activa" in renovacion
    assert "bienvenida a CDASOFT" not in renovacion
    assert "recibo de pago" in renovacion
    assert "factura electrónica se enviará por separado" not in renovacion


def test_asunto():
    assert asunto_licencia(nombre_cda="CDA Los Pinos", plan="Básico", es_primera=True) == (
        "CDA Los Pinos — Licencia Básico activa y contrato de respaldo | CDASOFT"
    )
    assert "renovada" in asunto_licencia(nombre_cda="CDA Los Pinos", plan="Básico", es_primera=False)
    assert asunto_licencia(nombre_cda="CDA Los Pinos", plan="Básico", es_primera=False, reenvio=True).startswith(
        "Reenvío:"
    )
