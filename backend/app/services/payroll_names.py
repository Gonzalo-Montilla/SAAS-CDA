from __future__ import annotations

import re

_NAME_PARTICLES = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "DA", "DO"}


def pretty_person_name(value: str | None) -> str | None:
    raw = re.sub(r"\s+", " ", (value or "").strip())
    if not raw:
        return None
    if not (raw.isupper() or raw.islower()):
        return raw
    out: list[str] = []
    for index, part in enumerate(raw.split(" ")):
        upper = part.upper()
        if index > 0 and upper in _NAME_PARTICLES:
            out.append(upper.lower())
            continue
        out.append(part[:1].upper() + part[1:].lower() if part else part)
    return " ".join(out) or None


def split_full_name(full_name: str) -> tuple[str | None, str | None, str | None, str | None]:
    parts = [p for p in re.split(r"\s+", (full_name or "").strip()) if p]
    if not parts:
        return None, None, None, None
    if len(parts) == 1:
        return parts[0], None, None, None
    if len(parts) == 2:
        return parts[0], None, parts[1], None
    if len(parts) == 3:
        return parts[0], None, parts[1], parts[2]
    return parts[0], " ".join(parts[1:-2]), parts[-2], parts[-1]
