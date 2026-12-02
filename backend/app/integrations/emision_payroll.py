"""Cliente HTTP e-Misión Integra (SSO + 102 de pruebas/producción)."""
from __future__ import annotations

import base64
import re
import time
from typing import Any

import httpx

from app.core.config import settings

_TOKEN: dict[str, Any] = {}


class EmisionError(Exception):
    def __init__(self, message: str, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def emision_ready() -> bool:
    return bool(
        (settings.EMISION_CLIENT_ID or "").strip()
        and (settings.EMISION_CLIENT_SECRET or "").strip()
        and (settings.EMISION_USERNAME or "").strip()
        and (settings.EMISION_PASSWORD or "").strip()
        and (settings.EMISION_SOFTWARE_ID or "").strip()
        and (settings.EMISION_SOFTWARE_PIN or "").strip()
    )


def _json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception:
        return {"raw": (resp.text or "")[:3000]}


def _detail(body: Any) -> str:
    if isinstance(body, str) and body.strip():
        return body.strip()[:2000]
    if isinstance(body, dict):
        msg = body.get("message") or body.get("error_description") or body.get("error")
        errs = body.get("errors") or body.get("data")
        if msg and errs:
            return f"{msg} — {errs}"[:2000]
        if msg:
            return str(msg)[:2000]
        return str(body)[:2000]
    return "e-Misión no respondió."


def access_token() -> str:
    cached = _TOKEN.get("access_token")
    exp = float(_TOKEN.get("expires_at") or 0)
    if cached and time.time() < exp - 60:
        return str(cached)
    url = (settings.EMISION_SSO_URL or "").strip()
    if not url:
        raise EmisionError("Falta EMISION_SSO_URL.")
    data = {
        "grant_type": "password",
        "client_id": settings.EMISION_CLIENT_ID,
        "client_secret": settings.EMISION_CLIENT_SECRET,
        "username": settings.EMISION_USERNAME,
        "password": settings.EMISION_PASSWORD,
    }
    try:
        resp = httpx.post(url, data=data, timeout=30.0, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise EmisionError(f"No se pudo entrar al SSO de e-Misión: {exc}") from exc
    body = _json(resp)
    if resp.status_code >= 400:
        raise EmisionError(_detail(body), status_code=resp.status_code, body=body)
    token = (body or {}).get("access_token") if isinstance(body, dict) else None
    if not token:
        raise EmisionError("e-Misión no devolvió access_token.", body=body)
    expires_in = int((body or {}).get("expires_in") or 3600)
    _TOKEN["access_token"] = token
    _TOKEN["expires_at"] = time.time() + max(60, expires_in)
    return str(token)


def _send_url(mode: str) -> str:
    if mode == "production":
        return (settings.EMISION_PAYROLL_PROD_URL or "").strip()
    return (settings.EMISION_PAYROLL_TEST_URL or "").strip()


def _lookup_url(send_url: str, emision_id: str) -> str:
    base = send_url.rstrip("/")
    for suffix in ("/test", "/production"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    return f"{base}/{emision_id}"


def post_payroll(payload: dict, *, mode: str) -> dict[str, Any]:
    url = _send_url(mode)
    if not url:
        raise EmisionError("Falta la URL de nómina de e-Misión.")
    token = access_token()
    try:
        resp = httpx.post(
            url,
            json=payload,
            timeout=60.0,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
    except httpx.HTTPError as exc:
        raise EmisionError(f"No se pudo enviar el documento de nómina: {exc}") from exc
    body = _json(resp)
    if resp.status_code >= 400:
        raise EmisionError(_detail(body), status_code=resp.status_code, body=body)
    return body if isinstance(body, dict) else {"raw": body}


def get_payroll(emision_id: str, *, mode: str) -> dict[str, Any]:
    url = _lookup_url(_send_url(mode), emision_id)
    token = access_token()
    try:
        resp = httpx.get(
            url,
            timeout=30.0,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
    except httpx.HTTPError as exc:
        raise EmisionError(f"No se pudo consultar el 102: {exc}") from exc
    body = _json(resp)
    if resp.status_code >= 400:
        raise EmisionError(_detail(body), status_code=resp.status_code, body=body)
    return body if isinstance(body, dict) else {"raw": body}


def extract_id(body: dict[str, Any]) -> str | None:
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    for key in ("id", "Id", "documentId", "document_id"):
        val = data.get(key) if isinstance(data, dict) else None
        if val:
            return str(val)
    return None


_CUNE_HEX = re.compile(r"^[0-9a-fA-F]{96}$")
_CUNE_KEYS = {
    "cune",
    "xmldocumentkey",
    "xml_document_key",
    "signed_xml_key",
    "documentkey",
}
_SKIP_WALK = {
    "xml_base64_bytes",
    "pdf_base64_bytes",
    "signed_xml",
    "xmlbase64bytes",
    "xmlbytes",
    "applicationresponsebytes",
    "attacheddocumentbytes",
}


def _as_cune(val: Any) -> str | None:
    if isinstance(val, str):
        text = val.strip()
        return text.lower() if _CUNE_HEX.match(text) else None
    if isinstance(val, dict):
        attrs = val.get("_attributes") if isinstance(val.get("_attributes"), dict) else {}
        if str(attrs.get("nil") or "").lower() in {"true", "1"}:
            return None
        for inner in (val.get("_value"), val.get("value"), val.get("#text")):
            found = _as_cune(inner)
            if found:
                return found
    return None


def payroll_cune(body: dict[str, Any]) -> str | None:
    """CUNE escrito en InformacionGeneral. No es el identificador que devuelve la DIAN.

    En la respuesta, el documento autorizado queda con el UUID de XmlDocumentKey
    (signed_xml_key). La anulación que pasó citó ese UUID. El de InformacionGeneral
    es otro hash: citarlo también lo rechazó la DIAN.
    """
    blobs: list[str] = []
    sources = [body]
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, dict):
        sources.append(data)
    for source in sources:
        for key, val in source.items():
            if str(key).lower() in {"xml_base64_bytes", "signed_xml", "xmlbase64bytes"} and isinstance(val, str) and val.strip():
                blobs.append(val)
    for blob in blobs:
        try:
            text = base64.b64decode(blob).decode("utf-8", errors="ignore")
        except Exception:
            continue
        tag = re.search(r"<InformacionGeneral\b[^>]*>", text)
        if not tag:
            continue
        match = re.search(r'\bCUNE="([0-9a-fA-F]{96})"', tag.group(0))
        if match:
            return match.group(1).lower()
    return None


def extract_cune(body: dict[str, Any]) -> str | None:
    found = extract_cunes(body)
    return found[0] if found else None


def extract_cunes(body: dict[str, Any]) -> list[str]:
    """Primero el UUID que devuelve la DIAN. El CUNE del XML solo si no vino ese UUID."""
    found = _walk_cunes(body)
    payroll = payroll_cune(body)
    if payroll and payroll not in found:
        found.append(payroll)
    return found


def _walk_cunes(obj: Any, depth: int = 0, found: list[str] | None = None) -> list[str]:
    if found is None:
        found = []
    if depth > 14:
        return found
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            if str(key).lower() in _CUNE_KEYS:
                cune = _as_cune(val)
                if cune and cune not in found:
                    found.append(cune)
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            if isinstance(val, (dict, list)):
                _walk_cunes(val, depth + 1, found)
    elif isinstance(obj, list):
        for item in obj:
            _walk_cunes(item, depth + 1, found)
    return found


def extract_generation(body: dict[str, Any]) -> tuple[str | None, str | None]:
    """Fecha y hora de generación del documento, si el PT las devuelve."""
    box: dict[str, str | None] = {"fecha": None, "hora": None}
    _walk_generation(body, box)
    if not box["fecha"] or not box["hora"]:
        xml_fecha, xml_hora = _generation_from_xml(body)
        box["fecha"] = box["fecha"] or xml_fecha
        box["hora"] = box["hora"] or xml_hora
    return box["fecha"], box["hora"]


def _generation_from_xml(body: dict[str, Any]) -> tuple[str | None, str | None]:
    """La hora real va en el XML firmado. El JSON de consulta no la trae suelta."""
    blobs: list[str] = []
    sources = [body]
    data = body.get("data")
    if isinstance(data, dict):
        sources.append(data)
    for source in sources:
        for key, val in source.items():
            if str(key).lower() in {"xml_base64_bytes", "signed_xml", "xmlbase64bytes"} and isinstance(val, str) and val.strip():
                blobs.append(val)
    for blob in blobs:
        try:
            text = base64.b64decode(blob).decode("utf-8", errors="ignore")
        except Exception:
            continue
        tag = re.search(r"<([^>]*\bHoraGen=\"(\d{2}:\d{2}:\d{2})[^\"]*\"[^>]*)>", text)
        if not tag:
            continue
        hora = tag.group(2)
        fecha_match = re.search(r'FechaGen="(\d{4}-\d{2}-\d{2})"', tag.group(1))
        return (fecha_match.group(1) if fecha_match else None), hora
    return None, None


def _walk_generation(obj: Any, box: dict[str, str | None], depth: int = 0) -> None:
    if depth > 14 or (box["fecha"] and box["hora"]):
        return
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            name = str(key).lower().replace("_", "")
            if name in {"fechagen", "fechageneracion"} and isinstance(val, str) and re.match(r"^\d{4}-\d{2}-\d{2}", val):
                box["fecha"] = box["fecha"] or val[:10]
            if name in {"horagen", "horageneracion"} and isinstance(val, str):
                match = re.match(r"^(\d{2}:\d{2}:\d{2})", val.strip())
                if match:
                    box["hora"] = box["hora"] or match.group(1)
            if isinstance(val, (dict, list)):
                _walk_generation(val, box, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _walk_generation(item, box, depth + 1)


def extract_status_message(body: dict[str, Any]) -> str | None:
    if not isinstance(body, dict):
        return None
    msg = body.get("message")
    if isinstance(msg, str) and msg.strip():
        return msg.strip()[:400]
    data = body.get("data") if isinstance(body.get("data"), dict) else None
    if isinstance(data, dict):
        nested = data.get("message")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()[:400]
    found = _walk_status_text(body)
    return found[:400] if found else None


def _walk_status_text(obj: Any, depth: int = 0) -> str | None:
    if depth > 14:
        return None
    if isinstance(obj, dict):
        for key in ("StatusMessage", "StatusDescription", "statusMessage", "statusDescription"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip() and str(val).lower() not in {"true", "false"}:
                return val.strip()
            if isinstance(val, dict):
                inner = val.get("_value") or val.get("value")
                if isinstance(inner, str) and inner.strip():
                    return inner.strip()
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            if isinstance(val, (dict, list)):
                found = _walk_status_text(val, depth + 1)
                if found:
                    return found
    elif isinstance(obj, list):
        for item in obj:
            found = _walk_status_text(item, depth + 1)
            if found:
                return found
    return None


def _walk_flag(obj: Any, names: set[str], depth: int = 0) -> str | None:
    if depth > 14:
        return None
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            if str(key).lower() in names and not isinstance(val, (dict, list)):
                text = str(val).strip()
                if text:
                    return text
            if isinstance(val, (dict, list)):
                found = _walk_flag(val, names, depth + 1)
                if found:
                    return found
    elif isinstance(obj, list):
        for item in obj:
            found = _walk_flag(item, names, depth + 1)
            if found:
                return found
    return None


def dian_rejected(body: dict[str, Any]) -> bool:
    """Un código largo no basta: la DIAN lo devuelve también cuando rechaza."""
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    if str((data or {}).get("status") or "") == "2":
        return True
    valid = _walk_flag(body, {"isvalid"})
    if valid is not None and valid.lower() in {"false", "0"}:
        return True
    code = _walk_flag(body, {"statuscode"})
    return bool(code) and code not in {"00", "0"}


def is_accepted(body: dict[str, Any]) -> bool:
    if dian_rejected(body):
        return False
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    if str((data or {}).get("status") or "") == "1":
        return True
    valid = _walk_flag(body, {"isvalid"})
    if valid is not None and valid.lower() in {"true", "1"}:
        return True
    code = _walk_flag(body, {"statuscode"})
    if code in {"00", "0"}:
        return True
    if extract_cune(body):
        return True
    if not isinstance(data, dict):
        return False
    legacy = str(data.get("StatusCode") or data.get("statusCode") or data.get("status") or "")
    return legacy in {"00", "0", "ACEPTADO", "aceptada", "Aceptado"}


def is_rejected(body: dict[str, Any]) -> bool:
    if dian_rejected(body):
        return True
    if extract_cune(body) or is_accepted(body):
        return False
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    if not isinstance(data, dict):
        return False
    message = str(data.get("message") or body.get("message") or "")
    return "proces" not in message.lower() and bool(message)
