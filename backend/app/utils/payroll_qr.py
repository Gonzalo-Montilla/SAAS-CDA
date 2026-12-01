"""CUNE en papel: URL del catálogo DIAN y QR (anexo T5.4)."""
from __future__ import annotations

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm


def cune_catalog_url(cune: str, *, ambiente: int | None) -> str:
    key = (cune or "").strip()
    host = "catalogo-vpfe-hab.dian.gov.co" if int(ambiente or 1) == 2 else "catalogovpfe.dian.gov.co"
    return f"https://{host}/document/searchqr?documentkey={key}"


def cune_qr_drawing(cune: str, *, ambiente: int | None, size_mm: float = 32) -> Drawing:
    url = cune_catalog_url(cune, ambiente=ambiente)
    widget = QrCodeWidget(url)
    bounds = widget.getBounds()
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    size = size_mm * mm
    drawing = Drawing(size, size, transform=[size / width, 0, 0, size / height, 0, 0])
    drawing.add(widget)
    return drawing


def cune_qr_svg(cune: str, *, ambiente: int | None, size: int = 132) -> str:
    url = cune_catalog_url(cune, ambiente=ambiente)
    widget = QrCodeWidget(url)
    qr = widget.qr
    qr.make()
    n = qr.getModuleCount()
    path: list[str] = []
    for row in range(n):
        for col in range(n):
            if qr.isDark(row, col):
                path.append(f"M{col} {row}h1v1h-1z")
    d = " ".join(path)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" '
        f'width="{size}" height="{size}" shape-rendering="crispEdges" role="img" '
        f'aria-label="Código QR del CUNE">'
        f'<rect width="{n}" height="{n}" fill="#ffffff"/>'
        f'<path fill="#0f172a" d="{d}"/></svg>'
    )
