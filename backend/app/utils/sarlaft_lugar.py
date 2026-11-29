"""Traduce códigos de lugar que CoreSoft trae en la cédula (no son DIVIPOLA)."""
from __future__ import annotations

import re


def humanize_lugar_colombia(raw: str | None, *, ciudad: str | None = None) -> str | None:
    """
    CoreSoft /api/cedula devuelve lugar_nacimiento y lugar_expedicion como un
    código numérico interno (p. ej. 24431079000), no como DIVIPOLA DANE (Palmira = 76520).
    En el mismo payload suele venir `ciudad` con el nombre (PALMIRA). Si el valor
    es solo dígitos, usamos esa ciudad; si no hay nombre, no mostramos el código.
    """
    val = str(raw or "").strip()
    if not val:
        return None
    if re.fullmatch(r"\d+", val):
        city = str(ciudad or "").strip()
        if city and not re.fullmatch(r"\d+", city):
            return city
        return None
    return val
