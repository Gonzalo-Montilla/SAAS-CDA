from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.utils.payroll_qr import cune_catalog_url, cune_qr_drawing

NAVY = colors.HexColor("#0a1d3d")
BRAND = colors.HexColor("#1f4ed8")
SLATE = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#475569")
LINE = colors.HexColor("#d9e2ef")
SOFT = colors.HexColor("#f8fafc")
BRAND_SOFT = colors.HexColor("#eef4ff")
WHITE = colors.white


def _money(value: int) -> str:
    return f"${int(value):,}".replace(",", ".")


def _p(text: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(xml_escape(str(text or "")), style)


def build_payroll_slip_pdf(
    *,
    tenant_name: str,
    nit: str | None,
    year: int,
    month: int,
    employee_name: str,
    document_label: str,
    cargo: str | None,
    pay_period: str,
    status: str,
    cune: str | None,
    issued_ambiente: int | None = None,
    sueldo: int,
    auxilio: int,
    extras: int,
    incapacidad: int,
    salud: int,
    pension: int,
    solidaridad: int,
    prestamo: int,
    libranza: int,
    devengado: int,
    deducido: int,
    neto: int,
    primera: int,
    segunda: int,
    days_worked: int,
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=12 * mm,
        bottomMargin=14 * mm,
        title=f"Desprendible {year}-{month:02d} {employee_name}",
    )
    styles = getSampleStyleSheet()
    band_title = ParagraphStyle(
        "band_title",
        parent=styles["Heading1"],
        fontSize=15,
        leading=18,
        textColor=WHITE,
        alignment=TA_LEFT,
        spaceAfter=2,
    )
    band_sub = ParagraphStyle(
        "band_sub",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#c5cae9"),
        alignment=TA_LEFT,
    )
    label = ParagraphStyle(
        "label",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=MUTED,
        alignment=TA_LEFT,
        spaceAfter=1,
    )
    value = ParagraphStyle(
        "value",
        parent=styles["Normal"],
        fontSize=10,
        leading=13,
        textColor=SLATE,
        alignment=TA_LEFT,
    )
    left = ParagraphStyle("l", parent=styles["Normal"], fontSize=9, alignment=TA_LEFT, leading=12, textColor=SLATE)
    right = ParagraphStyle("r", parent=styles["Normal"], fontSize=9, alignment=TA_RIGHT, leading=12, textColor=SLATE)
    head = ParagraphStyle("h", parent=styles["Normal"], fontSize=8, alignment=TA_LEFT, textColor=WHITE)
    head_r = ParagraphStyle("hr", parent=styles["Normal"], fontSize=8, alignment=TA_RIGHT, textColor=WHITE)
    foot = ParagraphStyle(
        "f",
        parent=styles["Normal"],
        fontSize=8,
        alignment=TA_CENTER,
        textColor=MUTED,
    )
    cune_hex = ParagraphStyle("cune", parent=left, fontName="Courier", fontSize=7, leading=9)

    header = Table(
        [
            [
                [
                    Paragraph("Desprendible de nómina", band_title),
                    Paragraph(
                        xml_escape(f"{tenant_name} · NIT {nit or '—'} · Periodo {year}-{month:02d} · {status}"),
                        band_sub,
                    ),
                ]
            ]
        ],
        colWidths=[178 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 12),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )

    who = Table(
        [
            [
                [_p("Trabajador", label), _p(employee_name, value)],
                [_p("Documento", label), _p(document_label, value)],
            ],
            [
                [_p("Cargo", label), _p(cargo or "—", value)],
                [_p("Días / forma de pago", label), _p(f"{days_worked} · {pay_period}", value)],
            ],
        ],
        colWidths=[89 * mm, 89 * mm],
    )
    who.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SOFT),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    story = [header, Spacer(1, 10), who, Spacer(1, 10)]

    rows = [
        [_p("Concepto", head), _p("Valor", head_r)],
        [_p("Sueldo del periodo", left), _p(_money(sueldo), right)],
        [_p("Auxilio de transporte", left), _p(_money(auxilio), right)],
        [_p("Horas extra y recargos", left), _p(_money(extras), right)],
        [_p("Incapacidad a cargo del CDA", left), _p(_money(incapacidad), right)],
        [_p("Total devengado", left), _p(_money(devengado), right)],
        [_p("Salud 4%", left), _p(_money(salud), right)],
        [_p("Pensión 4%", left), _p(_money(pension), right)],
        [_p("Fondo de solidaridad", left), _p(_money(solidaridad), right)],
        [_p("Préstamo", left), _p(_money(prestamo), right)],
        [_p("Libranza", left), _p(_money(libranza), right)],
        [_p("Total deducido", left), _p(_money(deducido), right)],
        [_p("Neto a pagar", left), _p(_money(neto), right)],
    ]
    if pay_period == "quincena":
        rows.append([_p("Primera quincena (sueldo y auxilio a la mitad)", left), _p(_money(primera), right)])
        rows.append([_p("Segunda quincena (descuentos van aquí)", left), _p(_money(segunda), right)])

    last = len(rows) - 1
    table = Table(rows, colWidths=[128 * mm, 50 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND),
                ("BACKGROUND", (0, 5), (-1, 5), SOFT),
                ("BACKGROUND", (0, 11), (-1, 11), SOFT),
                ("BACKGROUND", (0, 12), (-1, 12), BRAND_SOFT),
                ("FONTNAME", (0, 5), (-1, 5), "Helvetica-Bold"),
                ("FONTNAME", (0, 11), (-1, 11), "Helvetica-Bold"),
                ("FONTNAME", (0, 12), (-1, 12), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("LINEBELOW", (0, 1), (-1, last - 1), 0.3, LINE),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
            ]
        )
    )
    story.append(table)
    if cune:
        story.append(Spacer(1, 12))
        qr_url = cune_catalog_url(cune, ambiente=issued_ambiente)
        dian = Table(
            [
                [
                    cune_qr_drawing(cune, ambiente=issued_ambiente, size_mm=32),
                    [
                        _p("Código DIAN de este mes · Autorizada", value),
                        _p(cune, cune_hex),
                        _p(qr_url, cune_hex),
                    ],
                ]
            ],
            colWidths=[38 * mm, 140 * mm],
        )
        dian.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SOFT),
                    ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(dian)
    else:
        story.append(Spacer(1, 10))
        story.append(
            Paragraph(
                xml_escape("Sin código DIAN: este desprendible aún no se transmitió a la DIAN."),
                foot,
            )
        )
    story.append(Spacer(1, 14))
    story.append(Paragraph("CDASoft", foot))
    doc.build(story)
    return buffer.getvalue()
