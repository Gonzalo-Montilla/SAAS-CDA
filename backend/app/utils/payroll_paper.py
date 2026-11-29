from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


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
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Desprendible {year}-{month:02d} {employee_name}",
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=styles["Heading1"], fontSize=14, alignment=TA_CENTER, spaceAfter=4)
    sub = ParagraphStyle("s", parent=styles["Normal"], fontSize=9, alignment=TA_CENTER, textColor=colors.HexColor("#475569"))
    left = ParagraphStyle("l", parent=styles["Normal"], fontSize=9, alignment=TA_LEFT, leading=12)
    right = ParagraphStyle("r", parent=styles["Normal"], fontSize=9, alignment=TA_RIGHT)

    story = [
        Paragraph("Desprendible de nómina", title),
        Paragraph(xml_escape(f"{tenant_name} · NIT {nit or '—'}"), sub),
        Paragraph(xml_escape(f"Periodo {year}-{month:02d} · {status}"), sub),
        Spacer(1, 8),
        _p(f"<b>Trabajador:</b> {employee_name}", left),
        _p(f"<b>Documento:</b> {document_label}", left),
        _p(f"<b>Cargo:</b> {cargo or '—'}", left),
        _p(f"<b>Días:</b> {days_worked} · Pago: {pay_period}", left),
        Spacer(1, 8),
    ]

    rows = [
        [_p("Concepto", left), _p("Valor", right)],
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

    table = Table(rows, colWidths=[120 * mm, 50 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (0, 5), (-1, 5), colors.HexColor("#e2e8f0")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#ecfdf5")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
            ]
        )
    )
    story.append(table)
    if cune:
        story.append(Spacer(1, 10))
        story.append(_p(f"CUNE: {cune}", left))
    else:
        story.append(Spacer(1, 10))
        story.append(_p("Sin CUNE: este desprendible aún no se transmitió a la DIAN.", sub))
    doc.build(story)
    return buffer.getvalue()
