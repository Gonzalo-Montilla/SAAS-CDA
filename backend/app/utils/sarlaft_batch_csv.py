"""Lee el CSV de lote SARLAFT aunque Excel lo haya guardado raro (UTF-7, BOM, punto y coma)."""
from __future__ import annotations

import csv
import io

from app.services.sarlaft_hits import resolve_batch_subject_type

REQUIRED_COLUMNS = ("subject_type", "full_name", "doc_type", "doc_number", "email", "phone")

_HEADER_ALIASES = {
    "subject_type": "subject_type",
    "tipo_sujeto": "subject_type",
    "tipo_de_sujeto": "subject_type",
    "full_name": "full_name",
    "nombre": "full_name",
    "nombre_completo": "full_name",
    "razon_social": "full_name",
    "doc_type": "doc_type",
    "tipo_doc": "doc_type",
    "tipo_documento": "doc_type",
    "doc_number": "doc_number",
    "documento": "doc_number",
    "numero_documento": "doc_number",
    "email": "email",
    "correo": "email",
    "correo_electronico": "email",
    "phone": "phone",
    "telefono": "phone",
    "celular": "phone",
}


def _normalize_header(name: str) -> str:
    raw = (name or "").replace("\ufeff", "").strip().lower()
    raw = raw.replace(" ", "_").replace("-", "_")
    return _HEADER_ALIASES.get(raw, raw)


def decode_batch_csv_text(file_bytes: bytes) -> str:
    if not file_bytes:
        return ""
    if file_bytes.startswith(b"\xff\xfe") or file_bytes.startswith(b"\xfe\xff"):
        return file_bytes.decode("utf-16")
    if file_bytes.startswith(b"\xef\xbb\xbf"):
        return file_bytes[3:].decode("utf-8")
    as_latin = file_bytes.decode("latin-1", errors="replace")
    if "+AF8-" in as_latin or "+AEA-" in as_latin:
        try:
            return file_bytes.decode("utf-7")
        except Exception:
            pass
    try:
        return file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return file_bytes.decode("cp1252", errors="replace")


def parse_sarlaft_batch_csv(file_bytes: bytes) -> tuple[list[dict[str, str]], str | None]:
    text = decode_batch_csv_text(file_bytes).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return [], "El archivo CSV está vacío."
    first = text.split("\n", 1)[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    raw_fields = [str(c or "") for c in (reader.fieldnames or [])]
    fields = [_normalize_header(c) for c in raw_fields]
    if not fields or not set(REQUIRED_COLUMNS).issubset(set(fields)):
        leidos = ", ".join(raw_fields) if raw_fields else "ninguna"
        return [], (
            "No reconocimos las columnas del CSV. "
            "Si lo editaste en Excel, guarda de nuevo como «CSV UTF-8 (delimitado por comas)» "
            "o vuelve a descargar la plantilla y pega los datos sin cambiar la primera fila. "
            "Se esperaba: subject_type, full_name, doc_type, doc_number, email, phone. "
            f"Se leyó: {leidos}."
        )
    rows: list[dict[str, str]] = []
    for item in reader:
        mapped = {_normalize_header(str(k or "")): "" if v is None else str(v) for k, v in item.items()}
        if not any((mapped.get(col) or "").strip() for col in REQUIRED_COLUMNS):
            continue
        mapped["subject_type"] = resolve_batch_subject_type(
            mapped.get("subject_type"), mapped.get("doc_type")
        )
        rows.append(mapped)
    if not rows:
        return [], "El archivo CSV no tiene filas con datos."
    if len(rows) > 2000:
        return [], "El lote supera el máximo permitido (2000)."
    return rows, None
