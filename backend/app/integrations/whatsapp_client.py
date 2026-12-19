"""
Cliente HTTP WhatsApp Cloud API / 360dialog.

No envía si el CDA no conectó. Cada llamada es de un tenant; el token no se reutiliza
entre NIT.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

GRAPH_VERSION = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
DIALOG360_BASE = "https://waba-v2.360dialog.io"


@dataclass
class WhatsAppApiResult:
    ok: bool
    status_code: int
    message_id: str | None = None
    error: str | None = None
    display_phone: str | None = None
    verified_name: str | None = None
    quality_rating: str | None = None


def _truncate_error(text: str, limit: int = 500) -> str:
    raw = (text or "").strip()
    return raw[:limit] if raw else "Error WhatsApp"


def build_template_payload(
    to_e164: str,
    template_name: str,
    lang: str,
    body_params: list[str],
    url_button_suffix: str | None = None,
) -> dict:
    components = []
    if body_params:
        components.append(
            {
                "type": "body",
                "parameters": [{"type": "text", "text": str(p)[:1024]} for p in body_params],
            }
        )
    suffix = (url_button_suffix or "").strip()
    if suffix:
        components.append(
            {
                "type": "button",
                "sub_type": "url",
                "index": "0",
                "parameters": [{"type": "text", "text": suffix[:1024]}],
            }
        )
    return {
        "messaging_product": "whatsapp",
        "to": to_e164,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": lang or "es"},
            "components": components,
        },
    }


def build_text_payload(to_e164: str, cuerpo: str) -> dict:
    texto = (cuerpo or "").strip()[:4096]
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_e164,
        "type": "text",
        "text": {"body": texto or "Gracias por escribirnos."},
    }


def enviar_plantilla_cloud_api(
    *,
    phone_number_id: str,
    access_token: str,
    payload: dict,
    timeout: float = 20.0,
) -> WhatsAppApiResult:
    url = f"{GRAPH_BASE}/{phone_number_id.strip()}/messages"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    return _parse_send_response(resp)


def enviar_plantilla_dialog360(
    *,
    api_key: str,
    payload: dict,
    timeout: float = 20.0,
) -> WhatsAppApiResult:
    url = f"{DIALOG360_BASE}/messages"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                url,
                headers={
                    "D360-API-KEY": api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    return _parse_send_response(resp)


def probar_cloud_api(*, phone_number_id: str, access_token: str, timeout: float = 20.0) -> WhatsAppApiResult:
    url = (
        f"{GRAPH_BASE}/{phone_number_id.strip()}"
        "?fields=display_phone_number,verified_name,quality_rating"
    )
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, headers={"Authorization": f"Bearer {access_token}"})
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    if resp.status_code >= 400:
        return WhatsAppApiResult(ok=False, status_code=resp.status_code, error=_truncate_error(resp.text))
    data = {}
    try:
        data = resp.json()
    except Exception:
        pass
    if not isinstance(data, dict):
        data = {}
    return WhatsAppApiResult(
        ok=True,
        status_code=resp.status_code,
        display_phone=str(data.get("display_phone_number") or "") or None,
        verified_name=str(data.get("verified_name") or "") or None,
        quality_rating=str(data.get("quality_rating") or "") or None,
    )


def probar_dialog360(*, api_key: str, timeout: float = 20.0) -> WhatsAppApiResult:
    """Cloud API (waba-v2) no usa /v1/configs/phone_number del hosting on-premise."""
    headers = {"D360-API-KEY": api_key}
    urls = (
        f"{DIALOG360_BASE}/configs/phone_number",
        f"{DIALOG360_BASE}/whatsapp_business_profile",
        f"{DIALOG360_BASE}/v1/configs/webhook",
    )
    last_error = "No se pudo contactar 360dialog"
    last_status = 0
    try:
        with httpx.Client(timeout=timeout) as client:
            for url in urls:
                resp = client.get(url, headers=headers)
                if resp.status_code < 400:
                    display = None
                    try:
                        data = resp.json()
                    except Exception:
                        data = None
                    if isinstance(data, dict):
                        display = (
                            str(
                                data.get("display_phone_number")
                                or data.get("phone_number")
                                or ""
                            )
                            or None
                        )
                    return WhatsAppApiResult(
                        ok=True,
                        status_code=resp.status_code,
                        display_phone=display,
                    )
                last_status = resp.status_code
                last_error = _truncate_error(resp.text)
            # Auth probe: cuerpo vacío no envía a nadie; 400 = key válida, 401 = key mala.
            probe = client.post(
                f"{DIALOG360_BASE}/messages",
                headers={**headers, "Content-Type": "application/json"},
                json={"messaging_product": "whatsapp"},
            )
            if probe.status_code in (400, 422) or (
                probe.status_code < 400
            ):
                return WhatsAppApiResult(ok=True, status_code=probe.status_code)
            if probe.status_code != 404:
                last_status = probe.status_code
                last_error = _truncate_error(probe.text)
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    return WhatsAppApiResult(ok=False, status_code=last_status, error=last_error)


def _headers_dialog360(api_key: str) -> dict[str, str]:
    return {"D360-API-KEY": api_key, "Content-Type": "application/json"}


def _filas_y_siguiente(data: object) -> tuple[list[dict], str | None]:
    rows: list[dict] = []
    siguiente = None
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        rows = [x for x in data["data"] if isinstance(x, dict)]
        paging = data.get("paging")
        if isinstance(paging, dict):
            nxt = str(paging.get("next") or "").strip()
            siguiente = nxt or None
    elif isinstance(data, list):
        rows = [x for x in data if isinstance(x, dict)]
    return rows, siguiente


def _listar_plantillas_paginado(
    *,
    url: str,
    headers: dict[str, str],
    params: dict | None,
    timeout: float,
) -> tuple[list[dict], WhatsAppApiResult]:
    rows: list[dict] = []
    actual = url
    query = params
    try:
        with httpx.Client(timeout=timeout) as client:
            for _ in range(5):
                resp = client.get(actual, headers=headers, params=query)
                if resp.status_code >= 400:
                    return [], WhatsAppApiResult(
                        ok=False, status_code=resp.status_code, error=_truncate_error(resp.text)
                    )
                try:
                    data = resp.json()
                except Exception:
                    data = None
                pagina, siguiente = _filas_y_siguiente(data)
                rows.extend(pagina)
                if not siguiente:
                    return rows, WhatsAppApiResult(ok=True, status_code=resp.status_code)
                actual = siguiente
                query = None
    except Exception as exc:
        return [], WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    return rows, WhatsAppApiResult(ok=True, status_code=200)


def listar_plantillas_dialog360(*, api_key: str, timeout: float = 20.0) -> tuple[list[dict], WhatsAppApiResult]:
    return _listar_plantillas_paginado(
        url=f"{DIALOG360_BASE}/message_templates",
        headers=_headers_dialog360(api_key),
        params={"fields": "id,name,status,language,category,rejected_reason", "limit": 100},
        timeout=timeout,
    )


def crear_plantilla_dialog360(*, api_key: str, payload: dict, timeout: float = 30.0) -> WhatsAppApiResult:
    url = f"{DIALOG360_BASE}/message_templates"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=_headers_dialog360(api_key), json=payload)
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    if resp.status_code >= 400:
        return WhatsAppApiResult(ok=False, status_code=resp.status_code, error=_truncate_error(resp.text))
    template_id = None
    try:
        data = resp.json()
        if isinstance(data, dict):
            template_id = str(data.get("id") or "") or None
    except Exception:
        pass
    return WhatsAppApiResult(ok=True, status_code=resp.status_code, message_id=template_id)


def editar_plantilla_dialog360(*, api_key: str, template_id: str, payload: dict, timeout: float = 30.0) -> WhatsAppApiResult:
    url = f"{DIALOG360_BASE}/message_templates/{template_id.strip()}"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=_headers_dialog360(api_key), json=payload)
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    if resp.status_code >= 400:
        return WhatsAppApiResult(ok=False, status_code=resp.status_code, error=_truncate_error(resp.text))
    return WhatsAppApiResult(ok=True, status_code=resp.status_code, message_id=template_id.strip())


def listar_plantillas_cloud_api(*, waba_id: str, access_token: str, timeout: float = 20.0) -> tuple[list[dict], WhatsAppApiResult]:
    return _listar_plantillas_paginado(
        url=f"{GRAPH_BASE}/{waba_id.strip()}/message_templates",
        headers={"Authorization": f"Bearer {access_token}"},
        params={"fields": "id,name,status,language,category,rejected_reason", "limit": 100},
        timeout=timeout,
    )


def crear_plantilla_cloud_api(*, waba_id: str, access_token: str, payload: dict, timeout: float = 30.0) -> WhatsAppApiResult:
    url = f"{GRAPH_BASE}/{waba_id.strip()}/message_templates"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    if resp.status_code >= 400:
        return WhatsAppApiResult(ok=False, status_code=resp.status_code, error=_truncate_error(resp.text))
    template_id = None
    try:
        data = resp.json()
        if isinstance(data, dict):
            template_id = str(data.get("id") or "") or None
    except Exception:
        pass
    return WhatsAppApiResult(ok=True, status_code=resp.status_code, message_id=template_id)


def editar_plantilla_cloud_api(*, access_token: str, template_id: str, payload: dict, timeout: float = 30.0) -> WhatsAppApiResult:
    url = f"{GRAPH_BASE}/{template_id.strip()}"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except Exception as exc:
        return WhatsAppApiResult(ok=False, status_code=0, error=str(exc)[:500])
    if resp.status_code >= 400:
        return WhatsAppApiResult(ok=False, status_code=resp.status_code, error=_truncate_error(resp.text))
    return WhatsAppApiResult(ok=True, status_code=resp.status_code, message_id=template_id.strip())


def _parse_send_response(resp: httpx.Response) -> WhatsAppApiResult:
    if resp.status_code >= 400:
        return WhatsAppApiResult(ok=False, status_code=resp.status_code, error=_truncate_error(resp.text))
    message_id = None
    try:
        data = resp.json()
        if isinstance(data, dict):
            messages = data.get("messages")
            if isinstance(messages, list) and messages:
                message_id = str(messages[0].get("id") or "") or None
    except Exception:
        pass
    return WhatsAppApiResult(ok=True, status_code=resp.status_code, message_id=message_id)
