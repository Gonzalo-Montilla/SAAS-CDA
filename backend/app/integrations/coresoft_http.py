"""Cliente HTTP compartido para CoreSoft (RUNT, identidad, listas nacionales)."""
from __future__ import annotations

import time
from typing import Any
from urllib.parse import urljoin

import httpx

from app.core.config import settings


class CoreSoftError(Exception):
    def __init__(self, message: str, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def coresoft_enabled() -> bool:
    return bool(settings.CORESOFT_ENABLED) and bool((settings.CORESOFT_API_KEY or "").strip())


def _cache_get(key: str, ttl_seconds: int) -> dict[str, Any] | None:
    if ttl_seconds <= 0:
        return None
    row = _CACHE.get(key)
    if not row:
        return None
    expires_at, data = row
    if time.time() > expires_at:
        _CACHE.pop(key, None)
        return None
    out = dict(data)
    out["cached"] = True
    return out


def _cache_set(key: str, data: dict[str, Any], ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    _CACHE[key] = (time.time() + ttl_seconds, dict(data))


def _safe_json(resp: httpx.Response) -> dict[str, Any] | Any:
    try:
        return resp.json()
    except Exception:
        return {"raw": (resp.text or "")[:2000]}


def coresoft_get(
    service_path: str,
    *,
    params: dict[str, str],
    cache_key: str | None = None,
    ttl_seconds: int | None = None,
) -> dict[str, Any]:
    if not coresoft_enabled():
        raise CoreSoftError(
            "Consulta CoreSoft deshabilitada. Configure CORESOFT_ENABLED y CORESOFT_API_KEY."
        )
    api_key = (settings.CORESOFT_API_KEY or "").strip()
    ttl = int(ttl_seconds if ttl_seconds is not None else (settings.CORESOFT_SARLAFT_CACHE_TTL_SECONDS or 0))
    if cache_key:
        cached = _cache_get(cache_key, ttl)
        if cached:
            return cached

    base_url = (settings.CORESOFT_BASE_URL or "https://coresoft.solutions").rstrip("/") + "/"
    path = (service_path or "").strip() or "/"
    url = path if path.startswith("http") else urljoin(base_url, path.lstrip("/"))
    timeout = float(settings.CORESOFT_TIMEOUT_SECONDS or 15.0)
    headers = {
        "X-API-Key": api_key,
        "Accept": "application/json",
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, headers=headers, params=params)
    except httpx.HTTPError as exc:
        raise CoreSoftError(
            "No fue posible conectar con CoreSoft (error de red o DNS).",
            status_code=503,
            body=str(exc),
        ) from exc

    raw = _safe_json(resp)
    if resp.status_code >= 400:
        msg = "CoreSoft rechazó la consulta."
        if isinstance(raw, dict):
            msg = str(raw.get("message") or raw.get("error") or raw.get("detail") or msg)
        raise CoreSoftError(msg, status_code=resp.status_code, body=raw)
    if not isinstance(raw, dict):
        raise CoreSoftError("Respuesta inválida de CoreSoft.", body=raw)

    out = dict(raw)
    out["cached"] = False
    if cache_key:
        _cache_set(cache_key, out, ttl)
    return out
