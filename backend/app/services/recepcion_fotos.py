"""Fotos de recepción: archivos en disco; la base solo guarda la referencia.

Los trámites viejos pueden seguir con data URL en observaciones. La lectura
acepta ambos formatos. La escritura nueva deja `file:00.jpg` y el binario en
private_uploads/recepcion_fotos/{tenant_id}/{vehiculo_id}/.
"""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from uuid import UUID

from app.core.config import settings

FILE_PREFIX = "file:"
_DATA_URL_RE = re.compile(
    r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_SAFE_NAME_RE = re.compile(r"^[0-9]{2}\.(jpg|jpeg|png|webp)$", re.IGNORECASE)
_EXT_BY_MIME = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
_MIME_BY_EXT = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}
MAX_FOTO_BYTES = 8 * 1024 * 1024
MAX_FOTOS = 5


class RecepcionFotoError(ValueError):
    """Foto inválida o archivo ausente."""


def _storage_root() -> Path:
    raw = (getattr(settings, "RECEPCION_FOTOS_DIR", None) or "private_uploads/recepcion_fotos").strip()
    return Path(raw)


def vehiculo_dir(tenant_id: UUID | str, vehiculo_id: UUID | str) -> Path:
    return _storage_root() / str(tenant_id) / str(vehiculo_id)


def es_ref_archivo(valor: str | None) -> bool:
    s = (valor or "").strip()
    if not s.startswith(FILE_PREFIX):
        return False
    return bool(_SAFE_NAME_RE.match(s[len(FILE_PREFIX) :]))


def es_data_url(valor: str | None) -> bool:
    return bool(_DATA_URL_RE.match((valor or "").strip()))


def observaciones_tiene_base64(observaciones: str | None) -> bool:
    if not observaciones or "data:image" not in observaciones:
        return False
    try:
        parsed = json.loads(observaciones)
    except Exception:
        return "data:image" in observaciones
    if not isinstance(parsed, dict):
        return False
    fotos = parsed.get("fotos")
    if not isinstance(fotos, list):
        return False
    return any(isinstance(item, str) and es_data_url(item) for item in fotos)


def _parse_observaciones(observaciones: str | None) -> tuple[str, list[str], bool]:
    if observaciones is None:
        return "", [], False
    raw = str(observaciones)
    if not raw.strip():
        return "", [], False
    try:
        parsed = json.loads(raw)
    except Exception:
        return raw, [], False
    if not isinstance(parsed, dict):
        return raw, [], False
    texto_raw = parsed.get("texto")
    texto = "" if texto_raw is None else str(texto_raw)
    fotos: list[str] = []
    fotos_raw = parsed.get("fotos")
    if isinstance(fotos_raw, list):
        for item in fotos_raw:
            if isinstance(item, str) and item.strip():
                fotos.append(item.strip())
    return texto, fotos, True


def _decode_data_url(data_url: str) -> tuple[bytes, str]:
    match = _DATA_URL_RE.match(data_url.strip())
    if not match:
        raise RecepcionFotoError("La foto no es una imagen válida.")
    mime = match.group(1).lower()
    ext = _EXT_BY_MIME.get(mime)
    if not ext:
        raise RecepcionFotoError("Formato de foto no soportado.")
    try:
        payload = base64.b64decode(match.group(2), validate=False)
    except Exception as exc:
        raise RecepcionFotoError("No se pudo leer la foto.") from exc
    if not payload:
        raise RecepcionFotoError("La foto llegó vacía.")
    if len(payload) > MAX_FOTO_BYTES:
        raise RecepcionFotoError("La foto supera el tamaño máximo permitido.")
    return payload, ext


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def persistir_fotos_observaciones(
    observaciones: str | None,
    *,
    tenant_id: UUID | str,
    vehiculo_id: UUID | str,
) -> str | None:
    """Pasa las data URL a disco y deja en observaciones solo `file:NN.ext`."""
    texto, fotos, was_json = _parse_observaciones(observaciones)
    if not was_json:
        return observaciones
    if not fotos:
        return json.dumps({"texto": texto, "fotos": []}, ensure_ascii=False)

    dest_dir = vehiculo_dir(tenant_id, vehiculo_id)
    nuevas: list[str] = []
    escritos: list[Path] = []
    try:
        for idx, item in enumerate(fotos[:MAX_FOTOS]):
            if es_ref_archivo(item):
                nombre = item[len(FILE_PREFIX) :]
                path = dest_dir / nombre
                if not path.is_file():
                    raise RecepcionFotoError(f"Falta el archivo de la foto {idx + 1}.")
                nuevas.append(f"{FILE_PREFIX}{nombre}")
                continue
            if not es_data_url(item):
                raise RecepcionFotoError(f"La foto {idx + 1} no se puede guardar.")
            payload, ext = _decode_data_url(item)
            nombre = f"{idx:02d}.{ext}"
            path = dest_dir / nombre
            _atomic_write(path, payload)
            escritos.append(path)
            nuevas.append(f"{FILE_PREFIX}{nombre}")
    except Exception:
        for path in escritos:
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass
        raise
    return json.dumps({"texto": texto, "fotos": nuevas}, ensure_ascii=False)


def resolver_foto_data_url(
    ref: str | None,
    *,
    tenant_id: UUID | str,
    vehiculo_id: UUID | str,
) -> str | None:
    """Devuelve data URL para la pantalla. Acepta legado base64 o archivo."""
    valor = (ref or "").strip()
    if not valor:
        return None
    if es_data_url(valor):
        return valor
    if not es_ref_archivo(valor):
        return None
    nombre = valor[len(FILE_PREFIX) :]
    path = vehiculo_dir(tenant_id, vehiculo_id) / nombre
    if not path.is_file():
        return None
    ext = path.suffix.lstrip(".").lower()
    mime = _MIME_BY_EXT.get(ext, "image/jpeg")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def verificar_fotos_en_disco(
    observaciones: str | None,
    *,
    tenant_id: UUID | str,
    vehiculo_id: UUID | str,
) -> None:
    _texto, fotos, was_json = _parse_observaciones(observaciones)
    if not was_json:
        return
    for idx, item in enumerate(fotos):
        data_url = resolver_foto_data_url(
            item, tenant_id=tenant_id, vehiculo_id=vehiculo_id
        )
        if not data_url or not es_data_url(data_url):
            raise RecepcionFotoError(f"No se pudo releer la foto {idx + 1}.")
