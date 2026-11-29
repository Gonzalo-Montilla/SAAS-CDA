from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape as xml_escape

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.sarlaft_hits import consulted_list_rows, national_unavailable_labels
from app.utils.sarlaft_lugar import humanize_lugar_colombia
from app.utils.comprobantes_caja import (
    _download_remote_logo,
    _resolve_tenant_logo_path,
    _safe_text,
)

NAVY = colors.HexColor("#0f172a")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748b")
LINE = colors.HexColor("#e2e8f0")
SURFACE = colors.HexColor("#f8fafc")
GREEN = colors.HexColor("#166534")
GREEN_BG = colors.HexColor("#ecfdf5")
AMBER = colors.HexColor("#b45309")
AMBER_BG = colors.HexColor("#fffbeb")
RED = colors.HexColor("#b91c1c")
RED_BG = colors.HexColor("#fef2f2")
SKY = colors.HexColor("#0369a1")
SKY_BG = colors.HexColor("#f0f9ff")
PAGE_W = 7.4 * inch

CERT_LIST_LABELS = {
    "ofac": "OFAC (Clinton)",
    "onu": "ONU (sanciones)",
    "europea": "Listas europeas",
    "policia": "Policía Nacional (antecedentes)",
    "procuraduria": "Procuraduría (antecedentes)",
    "contraloria": "Contraloría (boletín de responsables)",
}

CERT_OS_DETAIL = {
    "ofac": {
        "clean": "Sin coincidencia en lista OFAC (Clinton).",
        "hit": "Coincidencia en lista OFAC (Clinton).",
    },
    "onu": {
        "clean": "Sin coincidencia en listas de sanciones de la ONU.",
        "hit": "Coincidencia en listas de sanciones de la ONU.",
    },
    "europea": {
        "clean": "Sin coincidencia en listas de la Unión Europea / Reino Unido.",
        "hit": "Coincidencia en listas europeas.",
    },
}


def _safe_paragraph_text(value: object) -> str:
    return xml_escape(_safe_text(value))


def _logo_source(tenant_logo_url: Optional[str]):
    tenant_logo_local_path = _resolve_tenant_logo_path(tenant_logo_url)
    tenant_logo_remote_buffer = _download_remote_logo(tenant_logo_url)
    fallback_logo_path = Path(__file__).resolve().parent / "logo_cda.png"

    if tenant_logo_local_path and Path(tenant_logo_local_path).is_file():
        return tenant_logo_local_path
    if tenant_logo_remote_buffer:
        return tenant_logo_remote_buffer
    if fallback_logo_path.is_file():
        return str(fallback_logo_path)
    return None


def _cdasoft_logo_source() -> str | None:
    candidates = [
        Path(__file__).resolve().parent / "logo_cdasoft.png",
        Path(__file__).resolve().parent / "cdasoft_logo.png",
        Path(__file__).resolve().parent / "LOGO_CDA_SOFT-SIN FONDO.png",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return None


def _logo_in_box(path: str, box_w: float, box_h: float) -> Image:
    return Image(path, width=box_w, height=box_h, kind="proportional")


def _result_label_by_risk(risk_level: str) -> str:
    lv = (risk_level or "").strip().lower()
    if lv == "rojo":
        return "RECHAZADO"
    if lv == "amarillo":
        return "REQUIERE INFORMACIÓN ADICIONAL"
    return "FAVORABLE"


def _result_color_by_risk(risk_level: str):
    lv = (risk_level or "").strip().lower()
    if lv == "rojo":
        return RED
    if lv == "amarillo":
        return AMBER
    return GREEN


def _subject_type_label(subject_type: str) -> str:
    st = (subject_type or "").strip().lower()
    if st == "juridica":
        return "Persona jurídica"
    if st == "natural":
        return "Persona natural"
    return subject_type or "—"


def _qr_image_flowable(content: str, size: float = 1.0 * inch):
    qr = QrCodeWidget(content)
    bounds = qr.getBounds()
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    drawing = Drawing(size, size, transform=[size / width, 0, 0, size / height, 0, 0])
    drawing.add(qr)
    return drawing


def _list_status_display(status: str, mensaje: str | None) -> tuple[str, object, object]:
    st = (status or "").strip().lower()
    extra = f" — {mensaje}" if mensaje else ""
    if st == "hit":
        return (f"Coincidencia{extra}", RED, RED_BG)
    if st == "clean":
        return ("Sin coincidencias", GREEN, GREEN_BG)
    if st == "error_fuente":
        return (f"No respondió{extra}", SKY, SKY_BG)
    if st == "omitido":
        return (mensaje or "No aplica", MUTED, SURFACE)
    return (mensaje or "No consultado", MUTED, SURFACE)


def build_sarlaft_manual_certificate_pdf(
    *,
    tenant_nombre: str,
    tenant_nit: str | None,
    tenant_logo_url: str | None,
    certificate_code: str,
    verification_url: str,
    manual_check_id: str,
    fecha_consulta: datetime,
    fecha_emision: datetime,
    full_name: str,
    subject_type: str,
    doc_type: str | None,
    doc_number: str | None,
    email: str | None,
    phone: str | None,
    economic_activity: str | None,
    legal_representative: str | None,
    dataset: str,
    algorithm: str,
    risk_level: str,
    risk_score: float,
    hits_count: int,
    source_urls: list[str],
    national_sources: dict | None = None,
    identity_snapshot: dict | None = None,
    hits_json: dict | list | None = None,
    performed_by_name: str,
    performed_by_role: str,
    pdf_sha256_hex: str | None = None,
    notes: str | None = None,
) -> BytesIO:
    del dataset, algorithm, risk_score, hits_count, source_urls, performed_by_role
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        topMargin=0.42 * inch,
        bottomMargin=0.42 * inch,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
    )
    styles = getSampleStyleSheet()

    white_title = ParagraphStyle(
        "CertWhiteTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        textColor=colors.white,
        alignment=TA_LEFT,
        leading=14,
    )
    white_sub = ParagraphStyle(
        "CertWhiteSub",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#cbd5e1"),
        alignment=TA_LEFT,
        leading=11,
    )
    white_meta = ParagraphStyle(
        "CertWhiteMeta",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=colors.white,
        alignment=TA_RIGHT,
        leading=11,
    )
    section_style = ParagraphStyle(
        "CertSection",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        textColor=NAVY,
        alignment=TA_LEFT,
        spaceBefore=0,
        spaceAfter=6,
        leading=12,
    )
    body_style = ParagraphStyle(
        "CertBody",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=SLATE,
        alignment=TA_JUSTIFY,
        spaceAfter=6,
    )
    label_style = ParagraphStyle(
        "CertLabel",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        textColor=MUTED,
        alignment=TA_LEFT,
        leading=10,
    )
    value_style = ParagraphStyle(
        "CertValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        textColor=NAVY,
        alignment=TA_LEFT,
        leading=11,
    )
    cell_style = ParagraphStyle(
        "CertCell",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=NAVY,
        alignment=TA_LEFT,
        leading=11,
    )
    chip_style = ParagraphStyle(
        "CertChip",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        alignment=TA_CENTER,
        leading=11,
    )
    footer_style = ParagraphStyle(
        "CertFooter",
        parent=styles["Normal"],
        fontSize=7.5,
        textColor=MUTED,
        alignment=TA_CENTER,
        leading=10,
    )
    mono_style = ParagraphStyle(
        "CertMono",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=7,
        leading=9.5,
        textColor=SLATE,
        alignment=TA_LEFT,
    )
    banner_style = ParagraphStyle(
        "CertBanner",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor=colors.white,
        alignment=TA_CENTER,
        leading=15,
    )

    elements: list = []
    tenant_name = _safe_paragraph_text((tenant_nombre or "").strip() or "CDASOFT")
    tenant_nit_display = _safe_paragraph_text((tenant_nit or "").strip() or "—")
    result_label = _result_label_by_risk(risk_level)
    result_color = _result_color_by_risk(risk_level)
    is_natural = (subject_type or "").strip().lower() == "natural"

    logo_box_w = 1.55 * inch
    logo_box_h = 0.62 * inch
    tenant_logo = _logo_source(tenant_logo_url)
    cdasoft_logo = _cdasoft_logo_source()
    logo_left = (
        _logo_in_box(tenant_logo, logo_box_w, logo_box_h)
        if tenant_logo
        else Paragraph("<b>CDA</b>", cell_style)
    )
    logo_right = (
        _logo_in_box(cdasoft_logo, logo_box_w, logo_box_h)
        if cdasoft_logo
        else Paragraph("<b>CDASOFT</b>", cell_style)
    )
    logos = Table([[logo_left, logo_right]], colWidths=[PAGE_W / 2, PAGE_W / 2], rowHeights=[logo_box_h + 4])
    logos.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (0, 0), "LEFT"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(logos)
    elements.append(Spacer(1, 0.08 * inch))

    header_left = [
        Paragraph("CERTIFICADO SARLAFT", white_title),
        Paragraph("Validación de contraparte · Debida diligencia", white_sub),
        Paragraph(f"{tenant_name} · NIT {tenant_nit_display}", white_sub),
    ]
    header_right = [
        Paragraph(_safe_paragraph_text(certificate_code), white_meta),
        Paragraph(
            _safe_paragraph_text(
                f"Emitido {fecha_emision.strftime('%d/%m/%Y')} · {fecha_emision.strftime('%H:%M')}"
            ),
            ParagraphStyle("CertWhiteMeta2", parent=white_meta, fontName="Helvetica", textColor=colors.HexColor("#cbd5e1")),
        ),
    ]
    header = Table(
        [[header_left, header_right]],
        colWidths=[4.7 * inch, 2.7 * inch],
    )
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(header)
    elements.append(Spacer(1, 0.1 * inch))

    banner = Table(
        [[Paragraph(f"RESULTADO: {_safe_paragraph_text(result_label)}", banner_style)]],
        colWidths=[PAGE_W],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), result_color),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(banner)
    elements.append(Spacer(1, 0.14 * inch))

    elements.append(Paragraph("1. Contraparte consultada", section_style))
    ident = identity_snapshot if isinstance(identity_snapshot, dict) else {}

    def _raw(*keys: str) -> str:
        for key in keys:
            val = str(ident.get(key) or "").strip()
            if val:
                return val
        return ""

    ciudad_nombre = _raw("ciudad")
    if ciudad_nombre.isdigit():
        ciudad_nombre = ""
    lugar_exp = humanize_lugar_colombia(_raw("lugar_expedicion"), ciudad=ciudad_nombre) or ""
    lugar_nac = humanize_lugar_colombia(_raw("lugar_nacimiento"), ciudad=ciudad_nombre) or ""
    if not lugar_exp and ciudad_nombre:
        lugar_exp = ciudad_nombre
    if not lugar_nac and ciudad_nombre:
        lugar_nac = ciudad_nombre
    nacimiento = _raw("fecha_nacimiento", "birth_date")
    expedicion = _raw("fecha_expedicion")

    pairs: list[tuple[str, str]] = [
        ("Nombre / razón social", full_name),
        ("Tipo", _subject_type_label(subject_type)),
        ("Documento", f"{doc_type or ''} {doc_number or ''}".strip()),
        ("Consulta", fecha_consulta.strftime("%d/%m/%Y %H:%M")),
    ]
    if nacimiento:
        pairs.append(("Fecha de nacimiento", nacimiento))
    if expedicion or lugar_exp:
        pairs.append(("Expedición cédula", " · ".join([x for x in (expedicion, lugar_exp) if x])))
    if lugar_nac:
        pairs.append(("Lugar de nacimiento", lugar_nac))
    matricula = _raw("matricula")
    if matricula:
        pairs.append(("Matrícula RUES", matricula))
    if not is_natural:
        camara = _raw("camara")
        if camara:
            pairs.append(("Cámara de comercio", camara))
        if ciudad_nombre:
            pairs.append(("Ciudad", ciudad_nombre))
        estado_emp = _raw("estado")
        if estado_emp:
            pairs.append(("Estado RUES", estado_emp))
        tipo_soc = _raw("tipo_sociedad")
        if tipo_soc:
            pairs.append(("Tipo de sociedad", tipo_soc))
    ciiu = _raw("ciiu", "descripcion_ciiu")
    if ciiu:
        pairs.append(("CIIU / actividad", ciiu))
    if (economic_activity or "").strip():
        pairs.append(("Actividad económica", economic_activity.strip()))
    if (legal_representative or "").strip():
        pairs.append(("Representante legal", legal_representative.strip()))
    if (email or "").strip():
        pairs.append(("Correo", email.strip()))
    if (phone or "").strip():
        pairs.append(("Celular", phone.strip()))
    if notes and notes.strip():
        pairs.append(("Observaciones", notes.strip()))

    kv_cells = []
    row: list = []
    for label, value in pairs:
        cell = [
            Paragraph(_safe_paragraph_text(label.upper()), label_style),
            Paragraph(_safe_paragraph_text(value), value_style),
        ]
        row.append(cell)
        if len(row) == 2:
            kv_cells.append(row)
            row = []
    if row:
        row.append("")
        kv_cells.append(row)

    ident_table = Table(kv_cells, colWidths=[PAGE_W / 2, PAGE_W / 2])
    ident_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LINEAFTER", (0, 0), (0, -1), 0.4, LINE),
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(ident_table)
    elements.append(Spacer(1, 0.14 * inch))

    if hits_json is not None:
        list_rows_data = consulted_list_rows(hits_json)
    else:
        list_rows_data = consulted_list_rows(
            {
                "opensanctions": [],
                "national": national_sources if isinstance(national_sources, dict) else {},
            }
        )

    unavailable = national_unavailable_labels(national_sources if isinstance(national_sources, dict) else {})
    elements.append(Paragraph("2. Listas consultadas", section_style))
    elements.append(
        Paragraph(
            "Consulta en listas restrictivas para prevención de lavado de activos y financiación del terrorismo. "
            "Se reportan las listas, no el proveedor técnico.",
            body_style,
        )
    )

    list_table_rows = [
        [
            Paragraph("<b>LISTA</b>", label_style),
            Paragraph("<b>RESULTADO</b>", label_style),
            Paragraph("<b>DETALLE</b>", label_style),
        ]
    ]
    status_styles: list[tuple[int, object, object]] = []
    for i, item in enumerate(list_rows_data, start=1):
        key = str(item.get("key") or "")
        status = str(item.get("status") or "")
        text, fg, bg = _list_status_display(status, item.get("mensaje"))
        chip = Paragraph(
            f"<b>{_safe_paragraph_text(text.split(' — ')[0])}</b>",
            ParagraphStyle(f"CertChip{i}", parent=chip_style, textColor=fg),
        )
        os_detail = CERT_OS_DETAIL.get(key, {})
        detail = (item.get("mensaje") or "").strip() or os_detail.get(status) or "—"
        if status == "error_fuente" and not item.get("mensaje"):
            detail = "La fuente no respondió. No es un hallazgo sobre el sujeto."
        list_label = CERT_LIST_LABELS.get(key) or str(item.get("label") or "")
        list_table_rows.append(
            [
                Paragraph(_safe_paragraph_text(list_label), cell_style),
                chip,
                Paragraph(_safe_paragraph_text(detail), ParagraphStyle("CertDetail", parent=cell_style, textColor=SLATE, fontName="Helvetica", fontSize=8)),
            ]
        )
        status_styles.append((i, fg, bg))

    lists_table = Table(list_table_rows, colWidths=[2.45 * inch, 1.55 * inch, 3.4 * inch])
    list_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), SURFACE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("ALIGN", (1, 1), (1, -1), "CENTER"),
    ]
    for idx, fg, bg in status_styles:
        list_cmds.append(("BACKGROUND", (1, idx), (1, idx), bg))
    lists_table.setStyle(TableStyle(list_cmds))
    elements.append(KeepTogether([lists_table]))

    if unavailable:
        elements.append(Spacer(1, 0.08 * inch))
        note = Table(
            [
                [
                    Paragraph(
                        f"<b>Consulta incompleta.</b> {', '.join(unavailable)} no respondió en el momento de esta "
                        "consulta. Eso no constituye un hallazgo negativo sobre la contraparte. "
                        "Se recomienda reconsultar en 15–30 minutos.",
                        ParagraphStyle("CertNote", parent=body_style, textColor=SKY, spaceAfter=0),
                    )
                ]
            ],
            colWidths=[PAGE_W],
        )
        note.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SKY_BG),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#bae6fd")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        elements.append(note)

    elements.append(Spacer(1, 0.14 * inch))
    elements.append(Paragraph("3. Concepto técnico de cumplimiento", section_style))

    risk = (risk_level or "").strip().lower()
    if risk == "rojo":
        concept_text = (
            "RECHAZADO. Se detectaron coincidencias. Se recomienda no vincular según el Manual SARLAFT del CDA "
            "hasta completar DDI."
        )
        concept_fg, concept_bg, concept_box = RED, RED_BG, colors.HexColor("#fecaca")
    elif risk == "amarillo":
        concept_text = (
            "REQUERIMIENTO ADICIONAL. Hay coincidencia parcial. El oficial decide si abre DDI. "
            "No tratar como limpio."
        )
        concept_fg, concept_bg, concept_box = AMBER, AMBER_BG, colors.HexColor("#fde68a")
    elif unavailable:
        concept_text = (
            "FAVORABLE en las listas que respondieron. La consulta quedó incompleta por una fuente no disponible; "
            "eso no es un hallazgo. Reconsultar en 15–30 min."
        )
        concept_fg, concept_bg, concept_box = GREEN, GREEN_BG, colors.HexColor("#a7f3d0")
    else:
        concept_text = (
            "FAVORABLE. No se encontraron vínculos con actividades delictivas en las listas consultadas. "
            "La contraparte es apta para vinculación comercial."
        )
        concept_fg, concept_bg, concept_box = GREEN, GREEN_BG, colors.HexColor("#a7f3d0")

    concept = Table(
        [
            [
                Paragraph(
                    _safe_paragraph_text(concept_text),
                    ParagraphStyle("CertConcept", parent=body_style, textColor=concept_fg, fontName="Helvetica-Bold", spaceAfter=0, alignment=TA_LEFT),
                )
            ]
        ],
        colWidths=[PAGE_W],
    )
    concept.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), concept_bg),
                ("BOX", (0, 0), (-1, -1), 0.8, concept_box),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(concept)
    elements.append(Spacer(1, 0.14 * inch))

    verify_block = [
        Paragraph("Verificación pública", section_style),
        Table(
            [
                [
                    _qr_image_flowable(verification_url, 0.95 * inch),
                    [
                        Paragraph(
                            "Escanee el código o abra el enlace para validar autenticidad de este certificado.",
                            body_style,
                        ),
                        Paragraph(_safe_paragraph_text(verification_url), mono_style),
                        Paragraph(
                            _safe_paragraph_text(f"Código: {certificate_code}"),
                            ParagraphStyle("CertCode", parent=value_style, fontSize=8, spaceBefore=4),
                        ),
                    ],
                ]
            ],
            colWidths=[1.15 * inch, 6.25 * inch],
        ),
    ]
    verify_block[1].setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, -1), SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(KeepTogether(verify_block))
    elements.append(Spacer(1, 0.14 * inch))

    firma_title = Paragraph("4. Firma y responsabilidad", section_style)
    firma_body = Table(
        [
            [
                Paragraph(
                    f"Documento generado automáticamente por {tenant_name} en cumplimiento de la Circular Única "
                    "de la Superintendencia de Transporte (Título VI) y de la Resolución 20213040044585 de 2021 "
                    "del Ministerio de Transporte, bajo las funciones del Oficial de Cumplimiento.",
                    body_style,
                )
            ],
            [Paragraph("_______________________________", ParagraphStyle("CertSign", parent=cell_style, alignment=TA_CENTER))],
            [Paragraph("<b>Oficial de cumplimiento</b>", ParagraphStyle("CertSign2", parent=label_style, alignment=TA_CENTER))],
            [Paragraph(_safe_paragraph_text(performed_by_name), ParagraphStyle("CertSign3", parent=value_style, alignment=TA_CENTER))],
            [
                Paragraph(
                    "Valide autenticidad con el código y el QR. Documento de soporte SARLAFT — CDASOFT."
                    + (f" SHA-256: {pdf_sha256_hex}" if pdf_sha256_hex else "")
                    + f" · Ref. {manual_check_id}",
                    footer_style,
                )
            ],
        ],
        colWidths=[PAGE_W],
    )
    firma_body.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("ALIGN", (0, 1), (0, 3), "CENTER"),
            ]
        )
    )
    elements.append(KeepTogether([firma_title, firma_body]))

    doc.build(elements)
    buffer.seek(0)
    return buffer
