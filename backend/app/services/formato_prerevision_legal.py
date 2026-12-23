"""Textos legales del PDF de pre-revisión: genérico o propio del CDA."""
from __future__ import annotations

import re
from typing import Any

MAX_TEXTO_LEGAL = 20000

CLAVE_CAPTURADO = "texto_legal_capturado"
CLAVE_CONDICIONES = "condiciones_contractuales_texto"
CLAVE_POLITICA = "politica_datos_texto"

_PLACEHOLDERS = ("nombre_cda", "nit", "telefono", "correo")
_SCRIPT_RE = re.compile(r"(?is)<script\b[^>]*>.*?</script>")
_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")


def normalizar_texto_legal(value: Any, *, campo: str) -> str:
    texto = "" if value is None else str(value)
    texto = texto.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    texto = _SCRIPT_RE.sub("", texto)
    texto = _TAG_RE.sub("", texto).strip()
    if len(texto) > MAX_TEXTO_LEGAL:
        raise ValueError(f"{campo} no puede superar {MAX_TEXTO_LEGAL} caracteres")
    return texto


def datos_marcadores_tenant(tenant: Any) -> dict[str, str]:
    if tenant is None:
        return {"nombre_cda": "", "nit": "", "telefono": "", "correo": ""}
    nombre = (getattr(tenant, "nombre_comercial", None) or getattr(tenant, "nombre", None) or "").strip()
    return {
        "nombre_cda": nombre,
        "nit": (getattr(tenant, "nit_cda", None) or "").strip(),
        "telefono": (getattr(tenant, "celular", None) or "").strip(),
        "correo": (getattr(tenant, "correo_electronico", None) or "").strip(),
    }


def aplicar_marcadores(texto: str, tenant: Any) -> str:
    if not texto:
        return ""
    datos = datos_marcadores_tenant(tenant)
    out = texto
    for clave in _PLACEHOLDERS:
        out = out.replace("{{" + clave + "}}", datos.get(clave) or "")
    return out


def textos_tenant(tenant: Any) -> tuple[str, str]:
    if tenant is None:
        return "", ""
    condiciones = (getattr(tenant, "formato_prerevision_condiciones", None) or "").strip()
    politica = (getattr(tenant, "formato_prerevision_politica_datos", None) or "").strip()
    return condiciones, politica


def capturar_textos_legales(
    formato_extra: dict[str, Any] | None,
    tenant: Any,
    *,
    previo: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Copia el texto vigente al registrar. En edición conserva la copia ya firmada."""
    if not isinstance(formato_extra, dict) or not formato_extra:
        return formato_extra

    out = dict(formato_extra)
    out.pop(CLAVE_CAPTURADO, None)
    out.pop(CLAVE_CONDICIONES, None)
    out.pop(CLAVE_POLITICA, None)

    if isinstance(previo, dict) and previo.get(CLAVE_CAPTURADO):
        out[CLAVE_CAPTURADO] = True
        out[CLAVE_CONDICIONES] = str(previo.get(CLAVE_CONDICIONES) or "")
        out[CLAVE_POLITICA] = str(previo.get(CLAVE_POLITICA) or "")
        return out

    # Trámite anterior a esta función: la reimpresión sigue en texto genérico,
    # aunque el CDA ya haya cargado condiciones propias.
    if isinstance(previo, dict) and previo:
        out[CLAVE_CAPTURADO] = True
        out[CLAVE_CONDICIONES] = ""
        out[CLAVE_POLITICA] = ""
        return out

    condiciones, politica = textos_tenant(tenant)
    out[CLAVE_CAPTURADO] = True
    out[CLAVE_CONDICIONES] = aplicar_marcadores(condiciones, tenant)
    out[CLAVE_POLITICA] = aplicar_marcadores(politica, tenant)
    return out


def textos_legales_para_pdf(
    formato_extra: dict[str, Any] | None,
    tenant: Any = None,
) -> tuple[str | None, str | None]:
    """
    Devuelve (condiciones, politica).
    None = usar el texto genérico de CDASoft / omitir la política propia.
    Un vehículo sin copia (histórico) se reimprime con el texto genérico.
    """
    del tenant
    extra = formato_extra if isinstance(formato_extra, dict) else {}
    if extra.get(CLAVE_CAPTURADO):
        condiciones = str(extra.get(CLAVE_CONDICIONES) or "").strip()
        politica = str(extra.get(CLAVE_POLITICA) or "").strip()
        return (condiciones or None), (politica or None)
    return None, None
