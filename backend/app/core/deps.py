"""
Dependencias de autenticación y permisos
"""
from datetime import datetime, timezone
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from typing import Optional
from uuid import UUID

from app.db.database import get_db
from app.core.security import decode_token
from app.core.modulos_extra import caja_es_solo_extra, rol_ya_tiene_modulo, tiene_modulo_extra
from app.core.sucursal_scope import assigned_sucursal_ids, resolve_active_sucursal_id
from app.models.usuario import Usuario, RolEnum
from app.models.saas_user import SaaSUser
from app.models.tenant import Tenant
from app.services.tenant_billing_state import refresh_tenant_billing_state

# OAuth2 scheme
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login",
    scheme_name="TenantOAuth2Password",
)
oauth2_scheme_saas = OAuth2PasswordBearer(
    tokenUrl="/api/v1/saas/auth/login",
    scheme_name="SaaSOAuth2Password",
)


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    """
    Obtener usuario actual desde token JWT
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudo validar las credenciales",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    # Decodificar token
    payload = decode_token(token)
    if payload is None:
        raise credentials_exception
    
    # Verificar que es access token
    if payload.get("type") != "access":
        raise credentials_exception

    # Verificar scope tenant
    if payload.get("auth_scope") != "tenant":
        raise credentials_exception
    
    # Obtener user_id
    user_id: Optional[str] = payload.get("sub")
    if user_id is None:
        raise credentials_exception

    token_tenant_id: Optional[str] = payload.get("tenant_id")
    if token_tenant_id is None:
        raise credentials_exception
    
    # Buscar usuario en base de datos
    try:
        user_uuid = UUID(user_id)
        token_tenant_uuid = UUID(token_tenant_id)
    except ValueError:
        raise credentials_exception
    
    user = db.query(Usuario).filter(Usuario.id == user_uuid).first()
    
    if user is None:
        raise credentials_exception
    
    if not user.activo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario inactivo"
        )

    if user.tenant_id != token_tenant_uuid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Contexto de tenant inv?lido",
            headers={"WWW-Authenticate": "Bearer"},
        )

    request.state.tenant_jwt_payload = payload

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tenant no encontrado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    refresh_tenant_billing_state(db, tenant)
    db.refresh(user)
    db.refresh(tenant)

    request_method = request.method if request else "GET"
    is_write_operation = request_method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    # Tras el periodo de gracia suave (5 días post-demo), bloqueo de escritura hasta contratar plan.
    if tenant.subscription_status in {"locked", "pending_plan"} and is_write_operation:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                "La suscripción demo finalizó y se requiere contratar un plan. "
                "La operación de escritura está bloqueada hasta completar el pago o contactar a soporte."
            ),
        )
    
    return user


def get_active_sucursal_id(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> UUID:
    """Sede operativa efectiva (validada) para el request actual."""
    payload = getattr(request.state, "tenant_jwt_payload", None)
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No se pudo resolver la sede activa",
        )
    return resolve_active_sucursal_id(db, current_user, payload)


def get_caja_sucursal_id(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> UUID:
    """
    Sede de caja. Si Caja llegó como extra de un rol de marca, solo las sedes
    marcadas al usuario. El resto de módulos de ese rol no se toca.
    """
    payload = getattr(request.state, "tenant_jwt_payload", None)
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No se pudo resolver la sede activa",
        )
    sid = resolve_active_sucursal_id(db, current_user, payload)
    if caja_es_solo_extra(db, current_user) and sid not in assigned_sucursal_ids(db, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La caja de este usuario solo cobra en las sedes que le marcaron. Cambia a una de esas sedes.",
        )
    return sid


def get_current_saas_user(
    token: str = Depends(oauth2_scheme_saas),
    db: Session = Depends(get_db)
) -> SaaSUser:
    """Obtener usuario global SaaS desde JWT."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudo validar las credenciales globales",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_token(token)
    if payload is None:
        raise credentials_exception

    if payload.get("type") != "access" or payload.get("auth_scope") != "saas":
        raise credentials_exception

    user_id = payload.get("sub")
    if user_id is None:
        raise credentials_exception

    try:
        user_uuid = UUID(user_id)
    except ValueError:
        raise credentials_exception

    user = db.query(SaaSUser).filter(SaaSUser.id == user_uuid).first()
    if user is None or not user.activo:
        raise credentials_exception

    token_session_version = payload.get("session_version")
    if token_session_version is not None and user.session_version != token_session_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesi?n global invalidada",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def require_role(allowed_roles: list[str]):
    """
    Dependency para verificar rol de usuario
    """
    def role_checker(current_user: Usuario = Depends(get_current_user)) -> Usuario:
        raw = current_user.rol
        rol_s = raw.value if hasattr(raw, "value") else str(raw)
        if rol_s not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permiso denegado. Roles permitidos: {', '.join(allowed_roles)}",
            )
        return current_user
    
    return role_checker


def require_saas_role(allowed_roles: list[str]):
    """Dependency para verificar rol global SaaS."""
    def role_checker(current_user: SaaSUser = Depends(get_current_saas_user)) -> SaaSUser:
        if current_user.rol_global not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permiso denegado. Roles globales permitidos: {', '.join(allowed_roles)}"
            )
        return current_user

    return role_checker


# Dependencias específicas por rol
def get_gerente(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    """Dueño de la marca (todas las sedes): Organización de NIT, Factus matriz, nuevas sucursales."""
    if current_user.rol != RolEnum.GERENTE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el gerente de la organización puede realizar esta acción",
        )
    return current_user


def get_admin(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    """Gerente de marca o administrador de sede(s)."""
    if current_user.rol not in (RolEnum.GERENTE, RolEnum.ADMINISTRADOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo gerentes o administradores pueden realizar esta acción"
        )
    return current_user


def _rol_o_modulo_extra(
    db: Session,
    current_user: Usuario,
    roles: tuple,
    modulo: str,
    detail: str,
) -> Usuario:
    if current_user.rol in roles or tiene_modulo_extra(db, current_user.id, modulo):
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def get_cajero_or_admin(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """Cajeros, administradores de sede, gerente, o quien tenga Caja sumada."""
    return _rol_o_modulo_extra(
        db,
        current_user,
        (RolEnum.CAJERO, RolEnum.ADMINISTRADOR, RolEnum.GERENTE),
        "caja",
        "Solo cajeros, administradores o gerentes pueden realizar esta acción",
    )


def get_cajero_contador_or_admin(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    """Cajeros, contadores, administradores o gerente (p. ej. catálogo municipios Factus en egresos)."""
    if current_user.rol not in (
        RolEnum.CAJERO,
        RolEnum.CONTADOR,
        RolEnum.ADMINISTRADOR,
        RolEnum.GERENTE,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tiene permiso para consultar datos de facturación electrónica.",
        )
    return current_user


def get_recepcionista_cajero_contador_or_admin(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    """Recepción, caja, contabilidad, administración de sede o gerencia para consultas operativas de FE."""
    if current_user.rol not in (
        RolEnum.RECEPCIONISTA,
        RolEnum.CAJERO,
        RolEnum.CONTADOR,
        RolEnum.ADMINISTRADOR,
        RolEnum.GERENTE,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tiene permiso para consultar datos de facturación electrónica.",
        )
    return current_user


def get_recepcionista_or_admin(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """Recepcionistas, administradores de sede, gerente, o Recepción sumada.

    El inspector consulta recepción por su rol y no pasa por aquí: registrar
    sigue cerrado para él aunque el módulo de consulta ya lo tenga.
    """
    return _rol_o_modulo_extra(
        db,
        current_user,
        (RolEnum.RECEPCIONISTA, RolEnum.ADMINISTRADOR, RolEnum.GERENTE),
        "recepcion",
        "Solo recepcionistas, administradores o gerentes pueden realizar esta acción",
    )


def get_comunicaciones(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    """Gerente, administrador de sede o comercial: campañas WhatsApp."""
    if current_user.rol not in (RolEnum.GERENTE, RolEnum.ADMINISTRADOR, RolEnum.COMERCIAL):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo gerentes, administradores o comerciales pueden gestionar campañas.",
        )
    return current_user


def get_agendamiento_or_admin(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """Recepcionistas, comerciales, administradores de sede, gerente, o Agendamiento sumado."""
    return _rol_o_modulo_extra(
        db,
        current_user,
        (RolEnum.RECEPCIONISTA, RolEnum.COMERCIAL, RolEnum.ADMINISTRADOR, RolEnum.GERENTE),
        "agendamiento",
        "Solo recepcionistas, comerciales, administradores o gerentes pueden realizar esta acción",
    )


def get_contador_or_admin(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    """Contadores, administradores de sede o gerente.

    No incluye Reportes extra: tarifas, tesorería, exógena y Factus siguen
    en este permiso. Reportes tiene el suyo.
    """
    if current_user.rol not in (RolEnum.CONTADOR, RolEnum.ADMINISTRADOR, RolEnum.GERENTE):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo contadores, administradores o gerentes pueden realizar esta acción"
        )
    return current_user


def get_reportes_acceso(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """Reportes del rol, o Reportes sumado. No abre tarifas ni tesorería."""
    return _rol_o_modulo_extra(
        db,
        current_user,
        (RolEnum.CONTADOR, RolEnum.ADMINISTRADOR, RolEnum.GERENTE),
        "reportes",
        "No tienes acceso a Reportes.",
    )


def require_acceso_calidad(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    if rol_ya_tiene_modulo(current_user.rol, "calidad") or tiene_modulo_extra(db, current_user.id, "calidad"):
        return current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="No tienes acceso a Calidad.",
    )


def require_calidad_o_agendamiento(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """El aviso de RTM lo toca Calidad y también Agendamiento (recepción)."""
    if (
        rol_ya_tiene_modulo(current_user.rol, "calidad")
        or rol_ya_tiene_modulo(current_user.rol, "agendamiento")
        or tiene_modulo_extra(db, current_user.id, "calidad")
        or tiene_modulo_extra(db, current_user.id, "agendamiento")
    ):
        return current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="No tienes acceso a este seguimiento.",
    )


def require_nomina_enabled_for_tenant(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")
    if not bool(getattr(tenant, "nomina_enabled", False)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes habilitado el módulo de nómina. Si deseas habilitarlo, escribe a soporte.",
        )
    return current_user


def require_exogena_enabled_for_tenant(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """
    Bloquea el módulo de Exógena cuando no está habilitado para el tenant.
    """
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant no encontrado",
        )
    if not bool(getattr(tenant, "exogena_enabled", False)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "No tienes habilitado el módulo de exógena. "
                "Si deseas habilitarlo, escribe a soporte."
            ),
        )
    return current_user


def require_sarlaft_enabled_for_tenant(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
) -> Usuario:
    """
    Bloquea SARLAFT cuando no está habilitado para el tenant.
    """
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant no encontrado",
        )
    if not bool(getattr(tenant, "sarlaft_enabled", False)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "No tienes habilitado el módulo SARLAFT. "
                "Si deseas habilitarlo, escribe a soporte."
            ),
        )
    return current_user


def get_saas_owner(current_user: SaaSUser = Depends(get_current_saas_user)) -> SaaSUser:
    """Solo owner global SaaS."""
    if current_user.rol_global != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo owner SaaS puede realizar esta acci?n"
        )
    return current_user
