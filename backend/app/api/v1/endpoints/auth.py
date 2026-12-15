"""
Endpoints de autenticación
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from pydantic import BaseModel, EmailStr
from datetime import datetime, timedelta, timezone
import secrets
from uuid import UUID

from app.core.deps import get_db, get_current_user, get_admin, get_active_sucursal_id
from app.core.security import (
    verify_password,
    get_password_hash,
    create_access_token,
    create_refresh_token,
    decode_token,
    validate_password_strength,
)
from app.core.config import settings
from app.core.sucursal_scope import (
    assert_sucursal_in_tenant,
    default_sucursal_id_for_login,
    parse_optional_sucursal_uuid,
    resolve_active_sucursal_id,
    resolve_refresh_sucursal_id,
    roles_con_sede_elegible,
    sucursal_belongs_to_tenant,
    sucursales_visibles_query,
    tenant_token_claims,
    user_may_operate_sucursal,
)
from app.models.usuario import Usuario
from app.models.tenant import Tenant
from app.models.sucursal import Sucursal
from app.models.password_reset_token import PasswordResetToken
from app.schemas.auth import Token, UserRegister, PasswordChange, RefreshTokenRequest, SwitchSucursalRequest
from app.schemas.usuario import (
    TenantBillingInfoResponse,
    TenantBrandingResponse,
    UsuarioResponse,
    SucursalBasica,
)
from app.core.modulos_extra import listar_modulos_extra, modulos_sumados
from app.services.recaudo import nombre_cuenta_principal
from app.services.tenant_billing_state import (
    billing_gate_for_demo_tenant,
    soft_grace_ends_at,
)
from app.utils.email import enviar_email, generar_email_recuperacion_password
from app.utils.audit import audit_login_success, audit_login_failed, create_audit_log
from app.models.audit_log import AuditAction

router = APIRouter()


def _issue_tokens(db: Session, user: Usuario, sucursal_id) -> Token:
    claims = tenant_token_claims(user, sucursal_id)
    access_token = create_access_token(claims)
    refresh_token = create_refresh_token(
        {
            "sub": str(user.id),
            "tenant_id": str(user.tenant_id),
            "sucursal_id": str(sucursal_id),
            "auth_scope": "tenant",
        }
    )
    return Token(access_token=access_token, refresh_token=refresh_token, token_type="bearer")


def utcnow_naive() -> datetime:
    """Retorna datetime UTC sin tzinfo para columnas TIMESTAMP sin zona."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
def register(
    user_data: UserRegister,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_admin),  # Solo admin puede crear usuarios
    default_sede_id: UUID = Depends(get_active_sucursal_id),
):
    """
    Registrar nuevo usuario (solo administradores)
    """
    # Verificar si el email ya existe
    existing_user = db.query(Usuario).filter(Usuario.email == user_data.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El email ya está registrado"
        )
    
    try:
        validate_password_strength(user_data.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    target_sede = user_data.sucursal_id or default_sede_id
    assert_sucursal_in_tenant(db, target_sede, admin.tenant_id)

    hashed_password = get_password_hash(user_data.password)
    new_user = Usuario(
        tenant_id=admin.tenant_id,
        sucursal_id=target_sede,
        email=user_data.email,
        hashed_password=hashed_password,
        nombre_completo=user_data.nombre_completo,
        rol=user_data.rol,
        activo=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return _issue_tokens(db, new_user, target_sede)


@router.post("/login", response_model=Token)
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """
    Login de usuario con email y contraseña
    """
    raw_form = await request.form()
    requested_tenant_slug = raw_form.get("tenant_slug")

    # Buscar usuario por email
    user = db.query(Usuario).filter(Usuario.email == form_data.username).first()
    
    if not user:
        # Auditar login fallido
        audit_login_failed(db, form_data.username, request, "Usuario no encontrado")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Verificar contraseña
    if not verify_password(form_data.password, user.hashed_password):
        # Auditar login fallido
        audit_login_failed(db, form_data.username, request, "Contraseña incorrecta")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Verificar que el usuario esté activo
    if not user.activo:
        # Auditar intento de login con usuario inactivo
        audit_login_failed(db, form_data.username, request, "Usuario inactivo")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario inactivo"
        )

    if requested_tenant_slug:
        tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
        if not tenant or tenant.slug.lower() != str(requested_tenant_slug).strip().lower():
            audit_login_failed(db, form_data.username, request, "Tenant slug inválido para usuario")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Este usuario no pertenece al tenant de esta URL",
                headers={"WWW-Authenticate": "Bearer"},
            )
    
    # Auditar login exitoso
    audit_login_success(db, user, request)

    sid = default_sucursal_id_for_login(db, user)
    raw_suc = raw_form.get("sucursal_id")
    if user.rol in roles_con_sede_elegible():
        parsed = parse_optional_sucursal_uuid(raw_suc)
        if parsed and user_may_operate_sucursal(db, user, parsed):
            sid = parsed

    return _issue_tokens(db, user, sid)


@router.post("/refresh", response_model=Token)
def refresh_token(
    request: RefreshTokenRequest,
    db: Session = Depends(get_db)
):
    """
    Renovar access token usando refresh token
    """
    # Decodificar refresh token
    payload = decode_token(request.refresh_token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido"
        )
    
    # Verificar que es un refresh token
    if payload.get("type") != "refresh" or payload.get("auth_scope") != "tenant":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido"
        )
    
    user_id = payload.get("sub")
    token_tenant_id = payload.get("tenant_id")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido"
        )
    if token_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido"
        )
    
    # Buscar usuario
    user = db.query(Usuario).filter(Usuario.id == user_id).first()
    if not user or not user.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado o inactivo"
        )

    try:
        if user.tenant_id != UUID(token_tenant_id):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token inválido para este tenant"
            )
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido"
        )
    
    sid = resolve_refresh_sucursal_id(db, user, payload)
    return _issue_tokens(db, user, sid)


@router.post("/switch-sucursal", response_model=Token)
def switch_sucursal(
    body: SwitchSucursalRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """
    Cambiar sede activa (JWT). Solo sedes permitidas para el usuario.
    """
    if current_user.rol not in roles_con_sede_elegible():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu rol no permite fijar la sede activa",
        )
    if not user_may_operate_sucursal(db, current_user, body.sucursal_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para operar en esa sede.",
        )
    return _issue_tokens(db, current_user, body.sucursal_id)


@router.get("/me", response_model=UsuarioResponse)
def get_current_user_info(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """
    Obtener información del usuario actual
    """
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se encontró la organización asociada al usuario.",
        )
    soft_end = soft_grace_ends_at(tenant.demo_ends_at) if tenant.demo_ends_at else None
    tb = TenantBillingInfoResponse(
        gate=billing_gate_for_demo_tenant(tenant),
        subscription_status=(tenant.subscription_status or "").strip(),
        plan_actual=(tenant.plan_actual or "").strip() or None,
        plan_ends_at=tenant.plan_ends_at,
        demo_ends_at=tenant.demo_ends_at,
        soft_grace_ends_at=soft_end,
    )
    payload = getattr(request.state, "tenant_jwt_payload", None)
    if not isinstance(payload, dict):
        payload = {}
    active_sid = resolve_active_sucursal_id(db, current_user, payload)
    sedes = (
        sucursales_visibles_query(db, current_user, solo_activas=True)
        .order_by(Sucursal.es_principal.desc(), Sucursal.nombre.asc())
        .all()
    )
    email_norm = (current_user.email or "").strip()
    if not email_norm:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="El usuario no tiene correo válido en base de datos.",
        )
    rol_raw = current_user.rol
    rol_str = rol_raw.value if hasattr(rol_raw, "value") else str(rol_raw)
    sucursales_out: list[SucursalBasica] = []
    for s in sedes:
        sucursales_out.append(
            SucursalBasica(
                id=s.id,
                nombre=(s.nombre or "").strip() or "Sede",
                codigo=s.codigo,
                activa=bool(s.activa),
                es_principal=bool(s.es_principal),
            )
        )
    branding = TenantBrandingResponse(
        nombre_comercial=(tenant.nombre_comercial or tenant.nombre or settings.APP_NAME).strip()
        or settings.APP_NAME,
        logo_url=tenant.logo_url,
        formato_prerevision_version=(tenant.formato_prerevision_version or "").strip() or None,
        color_primario=(tenant.color_primario or "#2563eb").strip() or "#2563eb",
        color_secundario=(tenant.color_secundario or "#0f172a").strip() or "#0f172a",
    )
    return UsuarioResponse(
        id=current_user.id,
        tenant_id=current_user.tenant_id,
        tenant_slug=tenant.slug,
        email=email_norm,
        nombre_completo=(current_user.nombre_completo or "").strip(),
        rol=rol_str,
        activo=bool(current_user.activo),
        created_at=current_user.created_at,
        modulos_extra=modulos_sumados(current_user.rol, listar_modulos_extra(db, current_user.id)),
        sucursal_id=current_user.sucursal_id,
        active_sucursal_id=active_sid,
        sucursales=sucursales_out,
        tenant_sedes_totales=tenant.sedes_totales,
        tenant_branding=branding,
        tenant_billing=tb,
        tenant_nomina_enabled=bool(getattr(tenant, "nomina_enabled", False)),
        tenant_exogena_enabled=bool(getattr(tenant, "exogena_enabled", False)),
        tenant_sarlaft_enabled=bool(getattr(tenant, "sarlaft_enabled", False)),
        tenant_motocarro_enabled=bool(getattr(tenant, "motocarro_enabled", False)),
        tenant_preventiva_sin_factus=bool(getattr(tenant, "preventiva_sin_factus", False)),
        tenant_peritaje_enabled=bool(getattr(tenant, "peritaje_enabled", False)),
        tenant_descuento_caja_enabled=bool(getattr(tenant, "descuento_caja_enabled", False)),
        tenant_cuenta_principal_nombre=nombre_cuenta_principal(tenant),
    )


@router.post("/change-password")
def change_password(
    request: Request,
    password_data: PasswordChange,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Cambiar contraseña del usuario actual
    """
    # Verificar contraseña actual
    if not verify_password(password_data.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Contraseña actual incorrecta"
        )
    
    try:
        validate_password_strength(password_data.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # Actualizar contraseña
    current_user.hashed_password = get_password_hash(password_data.new_password)
    db.commit()
    
    # Auditar cambio de contraseña
    create_audit_log(
        db=db,
        action=AuditAction.CHANGE_PASSWORD,
        description=f"Usuario cambió su propia contraseña: {current_user.email}",
        usuario=current_user,
        request=request
    )
    
    return {"message": "Contraseña actualizada exitosamente"}


# ==================== RECUPERACIÓN DE CONTRASEÑA ====================

class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


@router.post("/forgot-password")
def forgot_password(
    request: ForgotPasswordRequest,
    db: Session = Depends(get_db)
):
    """
    Solicitar recuperación de contraseña. Envía un email con enlace de recuperación.
    """
    # Buscar usuario por email
    usuario = db.query(Usuario).filter(Usuario.email == request.email).first()
    
    # Por seguridad, siempre devolvemos el mismo mensaje aunque el email no exista
    if not usuario:
        return {
            "message": "Si el email existe en el sistema, recibirás instrucciones para recuperar tu contraseña"
        }
    
    # Generar token único y seguro
    token = secrets.token_urlsafe(32)
    expira_en = utcnow_naive() + timedelta(minutes=30)  # Válido por 30 minutos
    
    # Guardar token en la base de datos
    reset_token = PasswordResetToken(
        usuario_id=usuario.id,
        token=token,
        expira_en=expira_en,
        usado=False
    )
    db.add(reset_token)
    db.commit()
    
    # Generar enlace de recuperación
    enlace_reset = f"{settings.FRONTEND_URL}/reset-password?token={token}"

    tenant = db.query(Tenant).filter(Tenant.id == usuario.tenant_id).first()
    tenant_nombre = (
        tenant.nombre_comercial
        if tenant and tenant.nombre_comercial
        else (tenant.nombre if tenant else None)
    )
    
    # Generar y enviar email
    cuerpo_email = generar_email_recuperacion_password(
        nombre=usuario.nombre_completo,
        enlace_reset=enlace_reset,
        tenant_nombre=tenant_nombre,
    )
    
    envio_exitoso = enviar_email(
        destinatario=usuario.email,
        asunto=f"Recuperación de contraseña - {tenant_nombre}" if tenant_nombre else "Recuperación de contraseña - CDASOFT",
        cuerpo_html=cuerpo_email
    )
    
    if not envio_exitoso:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al enviar el email. Intenta nuevamente más tarde"
        )
    
    return {
        "message": "Si el email existe en el sistema, recibirás instrucciones para recuperar tu contraseña"
    }


@router.post("/reset-password")
def reset_password(
    request: ResetPasswordRequest,
    db: Session = Depends(get_db)
):
    """
    Restablecer contraseña usando token válido
    """
    # Buscar token en la base de datos
    reset_token = db.query(PasswordResetToken).filter(
        PasswordResetToken.token == request.token
    ).first()
    
    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token inválido o expirado"
        )
    
    # Verificar que no haya sido usado
    if reset_token.usado:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este token ya fue utilizado"
        )
    
    # Verificar que no haya expirado
    if utcnow_naive() > reset_token.expira_en:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El token ha expirado. Solicita una nueva recuperación"
        )
    
    # Buscar usuario asociado
    usuario = db.query(Usuario).filter(Usuario.id == reset_token.usuario_id).first()
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado"
        )
    
    try:
        validate_password_strength(request.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # Actualizar contraseña
    usuario.hashed_password = get_password_hash(request.new_password)
    usuario.updated_at = utcnow_naive()
    
    # Marcar token como usado
    reset_token.usado = True
    
    db.commit()
    
    return {"message": "Contraseña actualizada exitosamente"}
