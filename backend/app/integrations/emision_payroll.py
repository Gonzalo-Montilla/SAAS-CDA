"""Cliente HTTP e-Misión Integra (SSO + 102 de pruebas/producción)."""
from __future__ import annotations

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
        raise EmisionError(f"No se pudo enviar el 102: {exc}") from exc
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


def extract_cune(body: dict[str, Any]) -> str | None:
    return _walk_cune(body)


def _walk_cune(obj: Any, depth: int = 0) -> str | None:
    if depth > 14:
        return None
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            if str(key).lower() in _CUNE_KEYS:
                found = _as_cune(val)
                if found:
                    return found
        for key, val in obj.items():
            if str(key).lower() in _SKIP_WALK:
                continue
            if isinstance(val, (dict, list)):
                found = _walk_cune(val, depth + 1)
                if found:
                    return found
    elif isinstance(obj, list):
        for item in obj:
            found = _walk_cune(item, depth + 1)
            if found:
                return found
    return None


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


def is_accepted(body: dict[str, Any]) -> bool:
    if extract_cune(body):
        return True
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    if not isinstance(data, dict):
        return False
    if data.get("isValid") is True:
        return True
    code = str(data.get("StatusCode") or data.get("statusCode") or data.get("status") or "")
    return code in {"00", "0", "ACEPTADO", "aceptada", "Aceptado"}


def is_rejected(body: dict[str, Any]) -> bool:
    if extract_cune(body):
        return False
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    if not isinstance(data, dict):
        return False
    if data.get("isValid") is False:
        return True
    code = str(data.get("StatusCode") or data.get("statusCode") or "")
    return code not in {"", "00", "0"} and "proces" not in str(data.get("message") or "").lower()
