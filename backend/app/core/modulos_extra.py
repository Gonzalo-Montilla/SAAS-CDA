"""
Módulos que se pueden sumar a un usuario sin inventar un rol nuevo.

El rol sigue siendo el oficio y la regla de sedes. La lista extra solo abre
el módulo completo, con su proceso normal. Organización, suscripción, nómina
y SARLAFT no se suman por aquí.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.usuario import RolEnum, UsuarioModuloExtra

# Orden fijo: la pantalla y la ficha lo muestran así.
MODULOS_ORDEN: tuple[str, ...] = (
    "recepcion",
    "caja",
    "agendamiento",
    "calidad",
    "reportes",
)

# Quién ya entra por el rol. Un checkbox de estos no se ofrece ni se guarda.
ROLES_DEL_MODULO: dict[str, frozenset[str]] = {
    "recepcion": frozenset({"gerente", "administrador", "recepcionista", "inspector"}),
    "caja": frozenset({"gerente", "administrador", "cajero"}),
    "agendamiento": frozenset({"gerente", "administrador", "recepcionista", "comercial"}),
    "calidad": frozenset({"gerente", "administrador", "contador", "comercial", "inspector"}),
    "reportes": frozenset({"gerente", "administrador", "contador"}),
}

_ROLES_CAJA_NATIVA = frozenset({"gerente", "administrador", "cajero"})
_ROLES_CAJA_PIDE_SEDE = frozenset({"contador", "oficial_cumplimiento"})


def rol_texto(rol) -> str:
    if isinstance(rol, RolEnum):
        return rol.value
    if hasattr(rol, "value") and not isinstance(rol, str):
        return str(rol.value)
    return str(rol or "").strip().lower()


def rol_ya_tiene_modulo(rol, modulo: str) -> bool:
    return rol_texto(rol) in ROLES_DEL_MODULO.get(modulo, frozenset())


def reporte_extra_limita_sede(rol) -> bool:
    """Gerente, contador y administrador ven el reporte como hoy. El resto, solo sus sedes."""
    return rol_texto(rol) not in {"gerente", "contador", "administrador"}


def normalizar_modulos_extra(rol, pedidos: list[str] | None) -> list[str]:
    """Quita lo desconocido (error) y lo que el rol ya abre (se ignora)."""
    if not pedidos:
        return []
    vistos: set[str] = set()
    for raw in pedidos:
        modulo = str(raw or "").strip().lower()
        if not modulo:
            continue
        if modulo not in ROLES_DEL_MODULO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ese módulo no se puede sumar a un usuario.",
            )
        if rol_ya_tiene_modulo(rol, modulo):
            continue
        vistos.add(modulo)
    return [modulo for modulo in MODULOS_ORDEN if modulo in vistos]


def caja_extra_exige_sedes(rol, extras: list[str]) -> bool:
    """Contador u oficial con Caja extra tienen que decir en qué sede cobran."""
    return "caja" in extras and rol_texto(rol) in _ROLES_CAJA_PIDE_SEDE


def modulos_sumados(rol, guardados: list[str]) -> list[str]:
    """Lo guardado que el rol todavía no abre. Sirve para la ficha y la sesión."""
    presentes = {str(modulo or "").strip().lower() for modulo in guardados}
    return [
        modulo
        for modulo in MODULOS_ORDEN
        if modulo in presentes and not rol_ya_tiene_modulo(rol, modulo)
    ]


def listar_modulos_extra(db: Session, usuario_id: UUID) -> list[str]:
    rows = (
        db.query(UsuarioModuloExtra.modulo)
        .filter(UsuarioModuloExtra.usuario_id == usuario_id)
        .all()
    )
    presentes = {r[0] for r in rows if r[0]}
    return [modulo for modulo in MODULOS_ORDEN if modulo in presentes]


def replace_modulos_extra(db: Session, usuario_id: UUID, extras: list[str]) -> None:
    db.query(UsuarioModuloExtra).filter(UsuarioModuloExtra.usuario_id == usuario_id).delete(
        synchronize_session=False
    )
    for modulo in extras:
        db.add(UsuarioModuloExtra(usuario_id=usuario_id, modulo=modulo))


def tiene_modulo_extra(db: Session, usuario_id: UUID, modulo: str) -> bool:
    if modulo not in ROLES_DEL_MODULO:
        return False
    row = (
        db.query(UsuarioModuloExtra.id)
        .filter(
            UsuarioModuloExtra.usuario_id == usuario_id,
            UsuarioModuloExtra.modulo == modulo,
        )
        .first()
    )
    return row is not None


def caja_es_solo_extra(db: Session, user) -> bool:
    """Caja llegó por la lista extra, no por el rol. Ahí la sede sí se limita."""
    if rol_texto(user.rol) in _ROLES_CAJA_NATIVA:
        return False
    return tiene_modulo_extra(db, user.id, "caja")
