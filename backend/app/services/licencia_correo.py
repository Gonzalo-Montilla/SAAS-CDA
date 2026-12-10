"""
Correo y PDF del contrato al activar una licencia paga.
No se envía en el demo. El fallo del correo no deshace el pago.
"""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timezone
from io import BytesIO
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    CondPageBreak,
    HRFlowable,
    KeepTogether,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.content.contrato_licencia import CONTRATO_LICENCIA
from app.models.tenant import Tenant
from app.services.saas_billing_plans import calculate_plan_quote
from app.utils.email import (
    enviar_email_con_adjuntos,
    generar_email_licencia_cdasoft,
)

logger = logging.getLogger(__name__)

_BOGOTA = ZoneInfo("America/Bogota")
_MESES = (
    "",
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
_PLAN_NOMBRE = {
    "basico": "Básico",
    "emprendedor": "Emprendedor",
    "empresa": "Empresa",
}


def plan_es_pago(plan_code: str | None) -> bool:
    code = (plan_code or "").strip().lower()
    return code in _PLAN_NOMBRE


def nombre_plan(plan_code: str | None) -> str:
    code = (plan_code or "").strip().lower()
    return _PLAN_NOMBRE.get(code, (plan_code or "").strip() or "Plan")


def formato_cop(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def fecha_larga(dt: datetime) -> str:
    if dt.tzinfo is None:
        local = dt.replace(tzinfo=timezone.utc).astimezone(_BOGOTA)
    else:
        local = dt.astimezone(_BOGOTA)
    return f"{local.day} de {_MESES[local.month]} de {local.year}"


def texto_sedes(sedes: int, adicionales: int) -> str:
    total = max(int(sedes), 1)
    extras = max(int(adicionales), 0)
    if total <= 1:
        return "1 (sede principal)"
    if extras <= 0:
        return f"{total} (sede principal + 1 sede anexa incluidas)"
    extra_txt = "1 sede adicional" if extras == 1 else f"{extras} sedes adicionales"
    return f"{total} (sede principal + 1 sede anexa incluidas; {extra_txt})"


def _en_bogota(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).astimezone(_BOGOTA)
    return dt.astimezone(_BOGOTA)


def texto_vigencia(inicio: datetime, fin: datetime, duracion_dias: int) -> str:
    dias = (_en_bogota(fin).date() - _en_bogota(inicio).date()).days if fin and inicio else duracion_dias
    if dias == int(duracion_dias):
        parentesis = f"({duracion_dias} días)"
    else:
        parentesis = f"(plan de {duracion_dias} días)"
    return f"{fecha_larga(inicio)} al {fecha_larga(fin)} {parentesis}"


def texto_valor(subtotal: float, iva: float, total: float) -> str:
    return f"${formato_cop(subtotal)} + IVA 19 % (${formato_cop(iva)}) = ${formato_cop(total)}"


def asunto_licencia(*, nombre_cda: str, plan: str, es_primera: bool, reenvio: bool = False) -> str:
    verbo = "activa" if es_primera else "renovada"
    base = f"{nombre_cda} — Licencia {plan} {verbo} y contrato de respaldo | CDASOFT"
    if reenvio:
        return f"Reenvío: {base}"
    return base


def _rellenar(plantilla: str, campos: dict[str, str]) -> str:
    texto = plantilla
    for clave, valor in campos.items():
        texto = texto.replace("{" + clave + "}", valor)
    return texto


def texto_contrato(
    *,
    razon_social: str,
    nit: str,
    correo: str,
    representante: str,
    direccion: str,
    plan: str,
    duracion_dias: int,
    inicio: datetime,
    fin: datetime,
    sedes: int,
    sedes_adicionales: int,
    precio_base: float,
    precio_sede_adicional: float,
    subtotal: float,
    iva: float,
    total: float,
    fecha_envio: datetime | None = None,
) -> str:
    envio = fecha_envio or datetime.now(timezone.utc)
    campos = {
        "razon_social": razon_social.strip() or "el CDA registrado en CDASOFT",
        "nit": (nit or "").strip() or "no registrado",
        "correo": (correo or "").strip() or "no registrado",
        "representante": (representante or "").strip() or "el representante registrado en CDASOFT",
        "direccion": (direccion or "").strip() or "la registrada en CDASOFT",
        "plan": plan,
        "duracion_dias": str(int(duracion_dias)),
        "inicio": fecha_larga(inicio),
        "fin": fecha_larga(fin),
        "sedes": texto_sedes(sedes, sedes_adicionales),
        "precio_base": formato_cop(precio_base),
        "sedes_adicionales": str(int(sedes_adicionales)),
        "precio_sede_adicional": formato_cop(precio_sede_adicional),
        "subtotal": formato_cop(subtotal),
        "iva": formato_cop(iva),
        "total": formato_cop(total),
        "fecha_envio": fecha_larga(envio),
    }
    return _rellenar(CONTRATO_LICENCIA, campos)


_NAVY = colors.HexColor("#1e3a8a")
_INK = colors.HexColor("#0f172a")
_MUTED = colors.HexColor("#475569")
_LINE = colors.HexColor("#e2e8f0")
_WASH = colors.HexColor("#f8fafc")
_ITEM_RE = re.compile(r"^(?:-\s+|\d+\.\s+)")


def _estilo_pdf() -> dict[str, ParagraphStyle]:
    base = dict(fontName="Helvetica", textColor=_INK, alignment=TA_LEFT)
    return {
        "marca": ParagraphStyle("pdfMarca", fontName="Helvetica", fontSize=8, leading=10, textColor=_NAVY, tracking=0.4),
        "titulo": ParagraphStyle("pdfTitulo", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=_INK, spaceAfter=2),
        "subtitulo": ParagraphStyle("pdfSub", fontName="Helvetica", fontSize=8.5, leading=11, textColor=_MUTED, spaceAfter=10),
        "etiqueta": ParagraphStyle("pdfEtiqueta", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=_NAVY, spaceBefore=8, spaceAfter=3),
        "clausula": ParagraphStyle("pdfClausula", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=_NAVY, spaceBefore=12, spaceAfter=4),
        "cuerpo": ParagraphStyle("pdfCuerpo", fontSize=9.5, leading=13, spaceAfter=6, **base),
        "parte": ParagraphStyle("pdfParte", fontSize=8.5, leading=11.5, textColor=_INK, **{k: base[k] for k in ("fontName", "alignment")}),
        "nota": ParagraphStyle("pdfNota", fontSize=8.5, leading=11.5, textColor=_INK, **{k: base[k] for k in ("fontName", "alignment")}),
        "item": ParagraphStyle("pdfItem", fontSize=9.5, leading=12.5, leftIndent=8, spaceAfter=2, **base),
        "firma_titulo": ParagraphStyle("pdfFirmaTitulo", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=_NAVY, spaceAfter=3),
        "firma": ParagraphStyle("pdfFirma", fontSize=8.5, leading=11, textColor=_INK, **{k: base[k] for k in ("fontName", "alignment")}),
        "tabla": ParagraphStyle("pdfTabla", fontSize=8.5, leading=11, textColor=_INK, **{k: base[k] for k in ("fontName", "alignment")}),
        "tabla_bold": ParagraphStyle("pdfTablaBold", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=_INK),
    }


def _parrafo(texto: str, estilo: ParagraphStyle) -> Paragraph:
    seguro = html.escape(texto).replace("\n", "<br/>")
    return Paragraph(seguro, estilo)


def _caja(flowable, fondo=_WASH) -> Table:
    tabla = Table([[flowable]], colWidths=[7.0 * inch])
    tabla.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), fondo),
                ("BOX", (0, 0), (-1, -1), 0.4, _LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return tabla


def _tabla_valores(lineas: list[str], estilos: dict[str, ParagraphStyle]) -> Table:
    filas = []
    for linea in lineas:
        limpia = linea[2:].strip() if linea.startswith("- ") else linea.strip()
        if ":" in limpia:
            concepto, valor = limpia.split(":", 1)
        else:
            concepto, valor = limpia, ""
        es_total = concepto.strip().lower().startswith("total")
        estilo = estilos["tabla_bold"] if es_total else estilos["tabla"]
        filas.append([Paragraph(html.escape(concepto.strip()), estilo), Paragraph(html.escape(valor.strip()), estilo)])
    tabla = Table(filas, colWidths=[4.6 * inch, 2.4 * inch])
    tabla.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -2), _WASH),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eef2ff")),
                ("LINEBELOW", (0, 0), (-1, -2), 0.3, _LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ]
        )
    )
    return tabla


def _bloque_lista(bloque: str, estilos: dict[str, ParagraphStyle]) -> list:
    lineas = [ln.strip() for ln in bloque.split("\n") if ln.strip()]
    intro = []
    items = []
    for linea in lineas:
        if _ITEM_RE.match(linea):
            items.append(_ITEM_RE.sub("", linea).strip())
        else:
            intro.append(linea)
    flujo = []
    if intro:
        flujo.append(_parrafo(" ".join(intro), estilos["cuerpo"]))
    if items:
        flujo.append(
            ListFlowable(
                [ListItem(_parrafo(item, estilos["item"]), leftIndent=12) for item in items],
                bulletType="bullet",
                start="•",
                leftIndent=14,
                bulletFontName="Helvetica",
                bulletFontSize=8,
                bulletColor=_NAVY,
                spaceBefore=0,
                spaceAfter=6,
            )
        )
    return flujo


def _firma(bloque: str, estilos: dict[str, ParagraphStyle]) -> Table:
    lineas = [ln.strip() for ln in bloque.split("\n") if ln.strip()]
    titulo = lineas[0] if lineas else ""
    resto = "<br/>".join(html.escape(ln) for ln in lineas[1:])
    contenido = [
        Paragraph(html.escape(titulo), estilos["firma_titulo"]),
        Paragraph(resto, estilos["firma"]),
    ]
    tabla = Table([[contenido]], colWidths=[3.35 * inch])
    tabla.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _WASH),
                ("BOX", (0, 0), (-1, -1), 0.4, _LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return tabla


def _encabezado_pagina(canvas, doc) -> None:
    canvas.saveState()
    ancho, alto = letter
    canvas.setFillColor(_NAVY)
    canvas.rect(0, alto - 32, ancho, 32, fill=1, stroke=0)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(0.75 * inch, alto - 20, "CDASOFT")
    canvas.drawRightString(ancho - 0.75 * inch, alto - 20, "Contrato de licencia")
    canvas.setFillColor(_MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(0.75 * inch, 24, "PROMETHEUS TECH S.A.S.")
    canvas.drawRightString(ancho - 0.75 * inch, 24, str(doc.page))
    canvas.restoreState()


def pdf_contrato(texto: str) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.72 * inch,
        bottomMargin=0.55 * inch,
        title="Contrato de licencia CDASOFT",
    )
    estilos = _estilo_pdf()
    bloques = [b.strip() for b in texto.split("\n\n") if b.strip()]
    story = [
        _parrafo("CDASOFT", estilos["marca"]),
        _parrafo("Contrato de licencia", estilos["titulo"]),
    ]
    firmas = []
    for bloque in bloques:
        if bloque.startswith("CONTRATO"):
            story.append(_parrafo(bloque, estilos["subtitulo"]))
            story.append(HRFlowable(width="100%", thickness=0.4, color=_LINE, spaceAfter=8))
        elif bloque.startswith("Entre los suscritos"):
            story.append(_parrafo("Partes", estilos["etiqueta"]))
        elif bloque.startswith("1. PROMETHEUS") or bloque.startswith("2. "):
            story.append(Spacer(1, 4))
            story.append(_caja(_parrafo(bloque, estilos["parte"])))
        elif bloque.startswith("EL CLIENTE acepta"):
            story.append(Spacer(1, 8))
            story.append(_caja(_parrafo(bloque, estilos["nota"]), colors.HexColor("#eef2ff")))
        elif bloque.startswith("CLÁUSULA"):
            titulo, _, resto = bloque.partition("\n")
            piezas = [_parrafo(titulo, estilos["clausula"])]
            if resto.strip():
                piezas.extend(_bloque_lista(resto, estilos))
            story.append(KeepTogether(piezas))
        elif bloque.split("\n", 1)[0].strip() in {"EL PROVEEDOR", "EL CLIENTE"}:
            firmas.append(_firma(bloque, estilos))
        else:
            lineas = [ln.strip() for ln in bloque.split("\n") if ln.strip()]
            guiones = [ln for ln in lineas if ln.startswith("- ")]
            if guiones and len(guiones) >= len(lineas) - 1:
                if not lineas[0].startswith("- "):
                    story.append(_parrafo(lineas[0], estilos["cuerpo"]))
                story.append(Spacer(1, 2))
                story.append(_tabla_valores(guiones, estilos))
                story.append(Spacer(1, 6))
            elif any(_ITEM_RE.match(ln) for ln in lineas):
                story.extend(_bloque_lista(bloque, estilos))
            else:
                story.append(_parrafo(bloque, estilos["cuerpo"]))
    if firmas:
        story.append(Spacer(1, 14))
        story.append(CondPageBreak(1.6 * inch))
        if len(firmas) == 1:
            story.append(firmas[0])
        else:
            pareja = Table([firmas[:2]], colWidths=[3.5 * inch, 3.5 * inch])
            pareja.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (0, 0), 8),
                        ("LEFTPADDING", (1, 0), (1, 0), 8),
                        ("RIGHTPADDING", (1, 0), (1, 0), 0),
                    ]
                )
            )
            story.append(pareja)
    doc.build(story, onFirstPage=_encabezado_pagina, onLaterPages=_encabezado_pagina)
    return buffer.getvalue()


def _cifras_plan(plan_code: str, sedes: int, subtotal: float | None, iva: float | None, total: float | None):
    plan, adicionales, sub_q, iva_q, total_q = calculate_plan_quote(plan_code, sedes)
    if subtotal is None or iva is None or total is None:
        subtotal, iva, total = sub_q, iva_q, total_q
    return plan, adicionales, float(subtotal), float(iva), float(total)


def enviar_correo_licencia(
    *,
    tenant: Tenant,
    plan_code: str,
    sedes: int,
    inicio: datetime,
    fin: datetime,
    duracion_dias: int,
    es_primera: bool,
    incluye_recibo: bool,
    subtotal: float | None = None,
    iva: float | None = None,
    total: float | None = None,
    adjuntos_extra: list[tuple[str, bytes, str]] | None = None,
    reenvio: bool = False,
) -> bool:
    """Envía el cuerpo y el PDF diligenciado. Devuelve False si no hay correo o el envío falla."""
    code = (plan_code or "").strip().lower()
    sedes = max(int(sedes), 1)
    if not plan_es_pago(code):
        return False
    destinatario = (tenant.correo_electronico or "").strip()
    if not destinatario:
        logger.info("Licencia sin correo de CDA; no se envía el contrato tenant=%s", tenant.slug)
        return False

    plan, adicionales, sub_f, iva_f, total_f = _cifras_plan(code, int(sedes), subtotal, iva, total)
    plan_txt = nombre_plan(code)
    razon = (tenant.nombre_comercial or tenant.nombre or "").strip()
    representante = (tenant.nombre_representante or "").strip()
    texto = texto_contrato(
        razon_social=razon,
        nit=tenant.nit_cda or "",
        correo=destinatario,
        representante=representante,
        direccion=tenant.direccion_facturacion or "",
        plan=plan_txt,
        duracion_dias=duracion_dias,
        inicio=inicio,
        fin=fin,
        sedes=int(sedes),
        sedes_adicionales=adicionales,
        precio_base=float(plan["base_price"]),
        precio_sede_adicional=float(plan["additional_branch_price"]),
        subtotal=sub_f,
        iva=iva_f,
        total=total_f,
    )
    pdf = pdf_contrato(texto)
    nombre_pdf = f"contrato_licencia_{tenant.slug or 'cda'}.pdf"
    html_correo = generar_email_licencia_cdasoft(
        nombre_saludo=representante,
        nombre_cda=razon or "tu CDA",
        plan=plan_txt,
        vigencia=texto_vigencia(inicio, fin, duracion_dias),
        sedes=texto_sedes(int(sedes), adicionales),
        valor=texto_valor(sub_f, iva_f, total_f),
        es_primera=es_primera,
        incluye_recibo=incluye_recibo,
    )
    adjuntos = [(nombre_pdf, pdf, "application/pdf")]
    for extra in adjuntos_extra or []:
        adjuntos.append(extra)
    try:
        return bool(
            enviar_email_con_adjuntos(
                destinatario=destinatario,
                asunto=asunto_licencia(
                    nombre_cda=razon or "Tu CDA",
                    plan=plan_txt,
                    es_primera=es_primera,
                    reenvio=reenvio,
                ),
                cuerpo_html=html_correo,
                adjuntos=adjuntos,
            )
        )
    except Exception:
        logger.exception("No se pudo enviar el contrato de licencia tenant=%s", tenant.slug)
        return False
