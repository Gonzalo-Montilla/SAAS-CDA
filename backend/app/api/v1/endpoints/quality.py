"""
Endpoints de calidad (encuestas de satisfacción por tenant).
"""
import uuid
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from statistics import mean
from typing import Any, Literal

from io import BytesIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, false, or_
from sqlalchemy.orm import Session

from app.api.v1.endpoints.vehiculos import (
    REINSPECCION_VENTANA_DIAS,
    _build_reinspeccion_context_for_origen,
    _es_peritaje,
    _es_servicio_preventiva,
)
from app.core.config import settings
from app.core.deps import (
    get_active_sucursal_id,
    get_db,
    require_acceso_calidad,
    require_calidad_o_agendamiento,
)
from app.models.audit_log import AuditAction, AuditLog
from app.services.formato_prerevision_legal import (
    aplicar_marcadores,
    normalizar_texto_legal,
    textos_tenant,
)
from app.services.motocarro_alcance import tenant_inspecciona_motocarro
from app.utils.recepcion_formato_extra_pdf import generar_recepcion_formato_extra_pdf
from app.models.quality import QualitySurveyInvite, QualitySurveyResponse
from app.models.rtm_reminder import RTMRenewalReminder
from app.models.sucursal import Sucursal
from app.models.tenant import Tenant
from app.models.usuario import RolEnum, Usuario
from app.models.vehiculo import EstadoVehiculo, VehiculoProceso
from app.utils.quality import process_due_quality_invites, utcnow_naive
from app.utils.rtm_reminders import (
    disable_rtm_renewal_reminder_for_vehicle,
    process_due_rtm_renewal_reminders,
    schedule_rtm_renewal_reminder_for_vehicle,
)
from app.utils.email import (
    enviar_email,
    generar_email_aprobacion_inspeccion_cliente,
    generar_email_peritaje_informe,
    generar_email_recordatorio_control_preventivo,
    generar_email_recordatorio_proxima_rtm,
    generar_email_rechazo_reinspeccion_cliente,
)
from app.services.whatsapp_tenant import (
    enlace_agendar_publico,
    enviar_aviso_aprobacion,
    enviar_aviso_preventiva,
    enviar_aviso_reinspeccion,
    enviar_aviso_rtm,
)
from app.utils.nombres import formatear_nombre_comercial
from app.utils.tenant_logo import normalize_external_logo_url, save_tenant_logo_upload

router = APIRouter()


def _now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _nombre_cda(tenant: Tenant | None) -> str:
    if tenant and tenant.nombre_comercial:
        return formatear_nombre_comercial(tenant.nombre_comercial, "CDASOFT")
    if tenant and tenant.nombre:
        return formatear_nombre_comercial(tenant.nombre, "CDASOFT")
    return "CDASOFT"


def _enviar_whatsapp_reinspeccion(db: Session, tenant: Tenant | None, vehiculo: VehiculoProceso) -> None:
    try:
        enviar_aviso_reinspeccion(
            db,
            tenant_id=vehiculo.tenant_id,
            celular=vehiculo.cliente_telefono,
            nombre_cliente=vehiculo.cliente_nombre or "Cliente",
            nombre_cda=_nombre_cda(tenant),
            placa=vehiculo.placa or "",
        )
    except Exception as exc:
        print(f"[WARN] No se pudo enviar WhatsApp de reinspección: {exc}")


def _enviar_whatsapp_aprobacion(db: Session, tenant: Tenant | None, vehiculo: VehiculoProceso) -> None:
    try:
        enviar_aviso_aprobacion(
            db,
            tenant_id=vehiculo.tenant_id,
            celular=vehiculo.cliente_telefono,
            nombre_cliente=vehiculo.cliente_nombre or "Cliente",
            nombre_cda=_nombre_cda(tenant),
            placa=vehiculo.placa or "",
        )
    except Exception as exc:
        print(f"[WARN] No se pudo enviar WhatsApp de aprobación: {exc}")


def _notificar_resultado_inspeccion_cliente(
    db: Session,
    *,
    tenant: Tenant | None,
    vehiculo: VehiculoProceso,
    resultado: Literal["aprobado", "rechazado"],
    observacion: str = "",
    asunto_rechazo: str | None = None,
) -> None:
    nombre_cda = _nombre_cda(tenant)
    cliente_email = (vehiculo.cliente_email or "").strip().lower()
    es_preventiva = _es_servicio_preventiva(getattr(vehiculo, "tipo_vehiculo", None))
    if resultado == "aprobado":
        if cliente_email:
            try:
                asunto = f"¡Felicitaciones! {vehiculo.placa} aprobó la inspección - {nombre_cda}"
                cuerpo_html = generar_email_aprobacion_inspeccion_cliente(
                    nombre_cda=nombre_cda,
                    nombre_cliente=vehiculo.cliente_nombre or "Cliente",
                    placa=vehiculo.placa or "",
                )
                sent = enviar_email(cliente_email, asunto, cuerpo_html)
                if not sent:
                    print("[WARN] Correo de aprobación no enviado (SMTP retornó false).")
            except Exception as email_exc:
                print(f"[WARN] No se pudo enviar correo de aprobación: {email_exc}")
        _enviar_whatsapp_aprobacion(db, tenant, vehiculo)
        return
    if cliente_email:
        try:
            asunto = asunto_rechazo or (
                f"Resultado de inspección preventiva - {vehiculo.placa} - {nombre_cda}"
                if es_preventiva
                else f"Resultado de inspección RTM - {vehiculo.placa} - {nombre_cda}"
            )
            cuerpo_html = generar_email_rechazo_reinspeccion_cliente(
                nombre_cda=nombre_cda,
                nombre_cliente=vehiculo.cliente_nombre or "Cliente",
                placa=vehiculo.placa or "",
                observacion_rechazo=observacion or "",
                correo_contacto_cda=(tenant.correo_electronico if tenant else None),
                telefono_contacto_cda=(tenant.celular if tenant else None),
                es_preventiva=es_preventiva,
            )
            sent = enviar_email(cliente_email, asunto, cuerpo_html)
            if not sent:
                print("[WARN] Correo de rechazo/reinspección no enviado (SMTP retornó false).")
        except Exception as email_exc:
            print(f"[WARN] No se pudo enviar correo de rechazo/reinspección: {email_exc}")
    _enviar_whatsapp_reinspeccion(db, tenant, vehiculo)


def _calidad_puede_elegir_sede(user: Usuario) -> bool:
    return user.rol in (RolEnum.GERENTE, RolEnum.CONTADOR)


def _parse_calidad_sucursal_id_param(raw: str | None) -> uuid.UUID | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return uuid.UUID(str(raw).strip())
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="sucursal_id inválido") from None


def _apply_calidad_sede_filter(
    query,
    db: Session,
    user: Usuario,
    sucursal_uuid: uuid.UUID | None,
    active_sucursal_id: uuid.UUID | None,
):
    """Gerente/contador: todo el tenant o una sede elegida. Operadores: sede del JWT."""
    if _calidad_puede_elegir_sede(user):
        if sucursal_uuid is not None:
            sede = (
                db.query(Sucursal)
                .filter(Sucursal.id == sucursal_uuid, Sucursal.tenant_id == user.tenant_id)
                .first()
            )
            if not sede:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sede no encontrada")
            return query.filter(QualitySurveyInvite.sucursal_id == sucursal_uuid)
        return query
    if active_sucursal_id is None:
        return query.filter(false())
    return query.filter(QualitySurveyInvite.sucursal_id == active_sucursal_id)


def _calidad_invite_visible_for_user(
    invite: QualitySurveyInvite,
    user: Usuario,
    active_sucursal_id: uuid.UUID | None,
) -> bool:
    if _calidad_puede_elegir_sede(user):
        return True
    if invite.sucursal_id is None:
        return False
    if active_sucursal_id is None:
        return False
    return invite.sucursal_id == active_sucursal_id


class QualitySummaryResponse(BaseModel):
    total_invitaciones: int
    total_respondidas: int
    total_pendientes: int
    promedio_general: float
    tasa_respuesta: float


class QualitySatisfactionDimensionAverages(BaseModel):
    atencion: float
    operacion: float
    instalaciones: float
    lealtad: float


class QualitySatisfactionSummaryResponse(BaseModel):
    total_respondidas: int
    en_riesgo: int
    en_riesgo_7d: int
    pct_insatisfaccion: float
    promedio_experiencia_global: float
    promedio_compuesto: float
    nps_recomendar: float
    respondidas_mostrador: int = 0
    respondidas_correo: int = 0
    dimensiones: QualitySatisfactionDimensionAverages
    ventana_dias: int | None = None


class QualitySatisfactionItem(BaseModel):
    invite_id: str
    response_id: str
    cliente_nombre: str
    cliente_email: str | None = None
    cliente_celular: str | None = None
    sucursal_nombre: str | None = None
    placa: str
    tipo_vehiculo: str
    responded_at: datetime | None = None
    experiencia_global: int
    recomendar_cda: int
    promedio_9: float
    en_riesgo: bool
    canal_respuesta: str | None = None  # mostrador | correo
    comentario: str | None = None
    facilidad_agendar_cita: int
    tiempo_espera_revision: int
    amabilidad_recepcion_caja: int
    limpieza_instalaciones: int
    amenidades_cda: int
    claridad_resultados_revision: int
    confianza_diagnostico_tecnico: int
    cajero_nombre: str | None = None
    recepcionista_nombre: str | None = None


class QualitySatisfactionListResponse(BaseModel):
    summary: QualitySatisfactionSummaryResponse
    items: list[QualitySatisfactionItem]
    total: int


class QualityTenantLogoResponse(BaseModel):
    logo_calidad_url: str | None = None
    logo_general_url: str | None = None
    formato_prerevision_version: str | None = None
    formato_prerevision_condiciones: str | None = None
    formato_prerevision_politica_datos: str | None = None


class FormatoPrerevisionTextosUpdate(BaseModel):
    condiciones: str | None = None
    politica_datos: str | None = None


class FormatoPrerevisionPreviewRequest(BaseModel):
    condiciones: str | None = None
    politica_datos: str | None = None


class QualityInviteItem(BaseModel):
    id: str
    cliente_nombre: str
    cliente_email: str | None = None
    cliente_celular: str | None = None
    sucursal_id: str | None = None
    sucursal_nombre: str | None = None
    placa: str
    tipo_vehiculo: str
    servicio: str = "rtm"
    status: str
    scheduled_send_at: datetime
    sent_at: datetime | None = None
    responded_at: datetime | None = None
    expires_at: datetime
    experiencia_global: int | None = None
    comentario: str | None = None
    certificado_entregado_at: datetime | None = None
    certificado_entregado_por: str | None = None
    revision_cierre_resultado: str | None = None
    revision_cierre_observacion: str | None = None
    revision_cierre_at: datetime | None = None
    correccion_cierre_disponible: bool = False
    created_at: datetime


class QualityInviteListResponse(BaseModel):
    items: list[QualityInviteItem]
    total: int


class QualityInviteDetailResponse(QualityInviteItem):
    facilidad_agendar_cita: int | None = None
    tiempo_espera_revision: int | None = None
    amabilidad_recepcion_caja: int | None = None
    limpieza_instalaciones: int | None = None
    amenidades_cda: int | None = None
    claridad_resultados_revision: int | None = None
    confianza_diagnostico_tecnico: int | None = None
    recomendar_cda: int | None = None
    cajero_nombre: str | None = None
    recepcionista_nombre: str | None = None


class QualityPublicSurveyInfo(BaseModel):
    token_valid: bool
    already_answered: bool
    expired: bool
    invite_id: str
    nombre_cda: str
    logo_url: str | None = None
    color_primario: str = "#2563eb"
    color_secundario: str = "#0f172a"
    cliente_nombre: str
    placa: str
    tipo_vehiculo: str


class QualityPublicSurveySubmitRequest(BaseModel):
    facilidad_agendar_cita: int = Field(ge=1, le=5)
    tiempo_espera_revision: int = Field(ge=1, le=5)
    amabilidad_recepcion_caja: int = Field(ge=1, le=5)
    limpieza_instalaciones: int = Field(ge=1, le=5)
    amenidades_cda: int = Field(ge=1, le=5)
    claridad_resultados_revision: int = Field(ge=1, le=5)
    confianza_diagnostico_tecnico: int = Field(ge=1, le=5)
    recomendar_cda: int = Field(ge=1, le=5)
    experiencia_global: int = Field(ge=1, le=5)
    comentario: str | None = Field(default=None, max_length=2000)


class RTMReminderItem(BaseModel):
    id: str
    vehiculo_id: str
    cliente_nombre: str
    cliente_email: str | None = None
    cliente_celular: str | None = None
    placa: str
    tipo_vehiculo: str
    next_due_at: datetime
    days_until_due: int
    urgency_window_days: int
    agendamiento_url: str | None = None
    nombre_cda: str | None = None
    status: str
    commercial_status: str
    commercial_notes: str | None = None
    assigned_to_name: str | None = None
    last_management_at: datetime | None = None
    last_management_channel: str | None = None
    management_count: int = 0
    next_contact_at: datetime | None = None
    sent_at: datetime | None = None
    last_manual_sent_at: datetime | None = None
    created_at: datetime


class RTMReminderSummary(BaseModel):
    total_upcoming: int
    due_45d: int
    due_30d: int
    due_15d: int
    due_8d: int
    no_management: int
    managed_count: int
    agendados: int
    conversion_agendado_pct: float


class RTMReminderCommercialUpdateRequest(BaseModel):
    commercial_status: str = Field(min_length=3, max_length=30)
    commercial_notes: str | None = Field(default=None, max_length=2000)
    assigned_to_name: str | None = Field(default=None, max_length=200)
    next_contact_at: datetime | None = None


class RTMReminderManualSendResponse(BaseModel):
    sent: bool
    message: str


class MarkCertificateDeliveredResponse(BaseModel):
    success: bool
    vehiculo_id: str
    resultado: Literal["aprobado", "rechazado", "informe"]
    certificado_entregado_at: datetime | None = None
    certificado_entregado_por: str | None = None
    observacion: str | None = None
    message: str


class MarkCertificateDeliveredRequest(BaseModel):
    resultado: Literal["aprobado", "rechazado", "informe"]
    observacion: str | None = Field(default=None, max_length=2000)


class CorrectInspectionResultRequest(BaseModel):
    motivo: str = Field(min_length=10, max_length=2000)
    sincronizar_reintento_pendiente: bool = True


class CorrectInspectionResultResponse(BaseModel):
    success: bool
    vehiculo_id: str
    placa: str
    resultado_anterior: str
    resultado_nuevo: Literal["aprobado", "rechazado"]
    reintento_sincronizado: bool
    reintento_vehiculo_id: str | None = None
    message: str


class RTMReminderTouchManagementRequest(BaseModel):
    channel: str = Field(min_length=3, max_length=30)
    auto_status: str | None = Field(default=None, max_length=30)


_IN_PERSON_SUBMIT_STATUSES = frozenset({"pending", "no_email", "sent", "failed"})


def _resolver_resultado_cierre_actual(vehiculo: VehiculoProceso) -> Literal["aprobado", "rechazado"] | None:
    resultado = (vehiculo.revision_cierre_resultado or "").strip().lower()
    if resultado == "informe" or _es_peritaje(getattr(vehiculo, "servicio", None)):
        return None
    if resultado == "aprobado":
        return "aprobado"
    if resultado == "rechazado":
        return "rechazado"
    if vehiculo.certificado_entregado_at is not None:
        return "aprobado"
    estado_raw = vehiculo.estado.value if hasattr(vehiculo.estado, "value") else str(vehiculo.estado)
    estado_norm = estado_raw.strip().lower()
    if estado_norm == "aprobado":
        return "aprobado"
    if estado_norm == "rechazado":
        return "rechazado"
    return None


def _correccion_cierre_disponible(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    vehiculo: VehiculoProceso | None,
) -> bool:
    if not vehiculo:
        return False
    if _resolver_resultado_cierre_actual(vehiculo) not in {"aprobado", "rechazado"}:
        return False
    if vehiculo.estado == EstadoVehiculo.REGISTRADO:
        return False
    origen = _resolve_reinspeccion_origen(db, tenant_id=tenant_id, vehiculo=vehiculo)
    vence_at = origen.fecha_registro + timedelta(days=REINSPECCION_VENTANA_DIAS)
    return _now_naive() <= vence_at


def _filtros_mismo_ciclo_servicio(tipo_origen: str | None) -> list:
    """RTM y preventiva no se mezclan al buscar un pendiente de caja."""
    if _es_servicio_preventiva(tipo_origen):
        return [VehiculoProceso.tipo_vehiculo == "preventiva"]
    return [
        and_(
            ~VehiculoProceso.tipo_vehiculo.in_(["preventiva", "pruebas_auditoria"]),
            or_(VehiculoProceso.servicio.is_(None), VehiculoProceso.servicio != "peritaje"),
        )
    ]


def _find_pending_registro_for_plate(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    placa: str,
    exclude_vehiculo_id: uuid.UUID,
    tipo_vehiculo: str | None = None,
) -> VehiculoProceso | None:
    return (
        db.query(VehiculoProceso)
        .filter(
            VehiculoProceso.tenant_id == tenant_id,
            VehiculoProceso.placa == placa,
            VehiculoProceso.estado == EstadoVehiculo.REGISTRADO,
            VehiculoProceso.fecha_pago.is_(None),
            VehiculoProceso.id != exclude_vehiculo_id,
            *_filtros_mismo_ciclo_servicio(tipo_vehiculo),
        )
        .order_by(VehiculoProceso.fecha_registro.desc())
        .first()
    )


def _resolve_reinspeccion_origen(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    vehiculo: VehiculoProceso,
) -> VehiculoProceso:
    if vehiculo.reinspeccion_origen_id is None:
        return vehiculo
    origen = (
        db.query(VehiculoProceso)
        .filter(
            VehiculoProceso.id == vehiculo.reinspeccion_origen_id,
            VehiculoProceso.tenant_id == tenant_id,
        )
        .first()
    )
    return origen or vehiculo


def _sync_pending_reinspeccion_registro(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    origen: VehiculoProceso,
) -> VehiculoProceso | None:
    root = _resolve_reinspeccion_origen(db, tenant_id=tenant_id, vehiculo=origen)
    es_ciclo_preventiva = _es_servicio_preventiva(getattr(root, "tipo_vehiculo", None))
    ctx = _build_reinspeccion_context_for_origen(
        db, tenant_id=tenant_id, origen=root, ciclo_preventiva=es_ciclo_preventiva
    )
    if not ctx["elegible"]:
        return None

    pending = (
        db.query(VehiculoProceso)
        .filter(
            VehiculoProceso.tenant_id == tenant_id,
            VehiculoProceso.placa == origen.placa,
            VehiculoProceso.estado == EstadoVehiculo.REGISTRADO,
            VehiculoProceso.fecha_pago.is_(None),
            VehiculoProceso.id != origen.id,
            or_(
                VehiculoProceso.reinspeccion_exenta.is_(False),
                VehiculoProceso.reinspeccion_exenta.is_(None),
            ),
            *_filtros_mismo_ciclo_servicio(getattr(root, "tipo_vehiculo", None)),
        )
        .order_by(VehiculoProceso.fecha_registro.desc())
        .first()
    )
    if not pending:
        return None

    intento_actual = int(ctx["intentos_usados"]) + 1
    pending.reinspeccion_exenta = True
    pending.reinspeccion_origen_id = root.id
    pending.reinspeccion_intento = intento_actual
    pending.reinspeccion_vence_at = ctx["vence_at"]
    pending.valor_rtm = Decimal(0)
    pending.comision_soat = Decimal(0)
    pending.total_cobrado = Decimal(0)
    pending.tiene_soat = False
    return pending


def _audit_inspection_correction(
    db: Session,
    *,
    current_user: Usuario,
    request: Request,
    vehiculo: VehiculoProceso,
    resultado_anterior: str,
    resultado_nuevo: str,
    motivo: str,
    synced_pending: VehiculoProceso | None,
    before_snapshot: dict[str, Any],
) -> None:
    ip_address = None
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        ip_address = forwarded.split(",")[0].strip()
    elif request.client:
        ip_address = request.client.host

    db.add(
        AuditLog(
            action=AuditAction.CORRECT_INSPECTION_RESULT.value,
            description=(
                f"Corrección de resultado de inspección: {vehiculo.placa} "
                f"({resultado_anterior} -> {resultado_nuevo})"
            ),
            usuario_id=current_user.id,
            usuario_email=current_user.email,
            usuario_nombre=current_user.nombre_completo,
            usuario_rol=current_user.rol.value if hasattr(current_user.rol, "value") else str(current_user.rol),
            ip_address=ip_address,
            user_agent=request.headers.get("User-Agent"),
            extra_data={
                "vehiculo_id": str(vehiculo.id),
                "placa": vehiculo.placa,
                "resultado_anterior": resultado_anterior,
                "resultado_nuevo": resultado_nuevo,
                "motivo": motivo,
                "before": before_snapshot,
                "reintento_sincronizado": synced_pending is not None,
                "reintento_vehiculo_id": str(synced_pending.id) if synced_pending else None,
            },
            success="success",
        )
    )


def _persist_quality_survey_response(
    db: Session,
    invite: QualitySurveyInvite,
    payload: QualityPublicSurveySubmitRequest,
    now: datetime,
    *,
    canal_respuesta: str,
) -> None:
    canal = (canal_respuesta or "").strip().lower()
    if canal not in {"mostrador", "correo"}:
        canal = "correo"
    response = QualitySurveyResponse(
        invite_id=invite.id,
        tenant_id=invite.tenant_id,
        facilidad_agendar_cita=payload.facilidad_agendar_cita,
        tiempo_espera_revision=payload.tiempo_espera_revision,
        amabilidad_recepcion_caja=payload.amabilidad_recepcion_caja,
        limpieza_instalaciones=payload.limpieza_instalaciones,
        amenidades_cda=payload.amenidades_cda,
        claridad_resultados_revision=payload.claridad_resultados_revision,
        confianza_diagnostico_tecnico=payload.confianza_diagnostico_tecnico,
        recomendar_cda=payload.recomendar_cda,
        experiencia_global=payload.experiencia_global,
        canal_respuesta=canal,
        comentario=(payload.comentario or "").strip() or None,
        created_at=now,
    )
    db.add(response)
    invite.status = "responded"
    invite.responded_at = now
    invite.updated_at = now


def _invite_to_item(
    invite: QualitySurveyInvite,
    response: QualitySurveyResponse | None,
    vehiculo: VehiculoProceso | None = None,
    entregador_nombre: str | None = None,
    correccion_cierre_disponible: bool = False,
) -> QualityInviteItem:
    return QualityInviteItem(
        id=str(invite.id),
        cliente_nombre=invite.cliente_nombre,
        cliente_email=invite.cliente_email,
        cliente_celular=invite.cliente_celular,
        sucursal_id=str(invite.sucursal_id) if invite.sucursal_id else None,
        sucursal_nombre=invite.sucursal_nombre,
        placa=invite.placa,
        tipo_vehiculo=invite.tipo_vehiculo,
        servicio=(getattr(vehiculo, "servicio", None) or "rtm") if vehiculo else "rtm",
        status=invite.status,
        scheduled_send_at=invite.scheduled_send_at,
        sent_at=invite.sent_at,
        responded_at=invite.responded_at,
        expires_at=invite.expires_at,
        experiencia_global=response.experiencia_global if response else None,
        comentario=response.comentario if response else None,
        certificado_entregado_at=(vehiculo.certificado_entregado_at if vehiculo else None),
        certificado_entregado_por=entregador_nombre,
        revision_cierre_resultado=(vehiculo.revision_cierre_resultado if vehiculo else None),
        revision_cierre_observacion=(vehiculo.revision_cierre_observacion if vehiculo else None),
        revision_cierre_at=(vehiculo.revision_cierre_at if vehiculo else None),
        correccion_cierre_disponible=correccion_cierre_disponible,
        created_at=invite.created_at,
    )


def _humanize_service(tipo_vehiculo: str) -> str:
    normalized = (tipo_vehiculo or "").strip().lower()
    mapping = {
        "moto": "Revisión técnico-mecánica de moto",
        "liviano_particular": "Revisión técnico-mecánica vehículo liviano particular",
        "liviano_publico": "Revisión técnico-mecánica vehículo liviano público",
        "pesado": "Revisión técnico-mecánica vehículo pesado",
        "motocarro_particular": "Revisión técnico-mecánica motocarro particular",
        "motocarro_publico": "Revisión técnico-mecánica motocarro público",
        "preventiva": "Servicio preventiva",
    }
    return mapping.get(normalized, normalized.replace("_", " ").title() or "Revisión técnico-mecánica")


def _format_fecha_es(target_date: datetime) -> str:
    months = [
        "enero",
        "febrero",
        "marzo",
        "abril",
        "mayo",
        "junio",
        "julio",
        "agosto",
        "septiembre",
        "octubre",
        "noviembre",
        "diciembre",
    ]
    return f"{target_date.day} de {months[target_date.month - 1]} de {target_date.year}"


RTM_DAYS_WINDOWS = {8, 15, 30, 45}


def _resolve_urgency_window(days_until_due: int) -> int:
    if days_until_due <= 8:
        return 8
    if days_until_due <= 15:
        return 15
    if days_until_due <= 30:
        return 30
    return 45


def _to_rtm_item(
    reminder: RTMRenewalReminder,
    now: datetime,
    agendamiento_url: str | None = None,
    nombre_cda: str | None = None,
) -> RTMReminderItem:
    days_until_due = (reminder.next_due_at.date() - now.date()).days
    return RTMReminderItem(
        id=str(reminder.id),
        vehiculo_id=str(reminder.vehiculo_id),
        cliente_nombre=reminder.cliente_nombre,
        cliente_email=reminder.cliente_email,
        cliente_celular=reminder.cliente_celular,
        placa=reminder.placa,
        tipo_vehiculo=reminder.tipo_vehiculo,
        next_due_at=reminder.next_due_at,
        days_until_due=days_until_due,
        urgency_window_days=_resolve_urgency_window(days_until_due),
        agendamiento_url=agendamiento_url,
        nombre_cda=nombre_cda,
        status=reminder.status,
        commercial_status=reminder.commercial_status or "pendiente",
        commercial_notes=reminder.commercial_notes,
        assigned_to_name=reminder.assigned_to_name,
        last_management_at=reminder.last_management_at,
        last_management_channel=reminder.last_management_channel,
        management_count=reminder.management_count or 0,
        next_contact_at=reminder.next_contact_at,
        sent_at=reminder.sent_at,
        last_manual_sent_at=reminder.last_manual_sent_at,
        created_at=reminder.created_at,
    )


def _require_logo_calidad_admin(user: Usuario) -> None:
    if user.rol not in (RolEnum.GERENTE, RolEnum.ADMINISTRADOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo gerencia o administración puede actualizar el formato de pre-revisión.",
        )


def _logo_calidad_response(tenant: Tenant) -> QualityTenantLogoResponse:
    condiciones, politica = textos_tenant(tenant)
    return QualityTenantLogoResponse(
        logo_calidad_url=tenant.logo_calidad_url,
        logo_general_url=tenant.logo_url,
        formato_prerevision_version=(tenant.formato_prerevision_version or "").strip() or None,
        formato_prerevision_condiciones=condiciones or None,
        formato_prerevision_politica_datos=politica or None,
    )


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return None


@router.get("/logo-calidad", response_model=QualityTenantLogoResponse)
def get_quality_logo_config(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")
    return _logo_calidad_response(tenant)


@router.put("/logo-calidad", response_model=QualityTenantLogoResponse)
def upsert_quality_logo_config(
    logo_url: str | None = Form(default=None),
    logo_file: UploadFile | None = File(default=None),
    formato_prerevision_version: str | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    _require_logo_calidad_admin(current_user)
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")

    version_payload_provided = formato_prerevision_version is not None
    if logo_file is None and not (logo_url or "").strip() and not version_payload_provided:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes enviar logo_url, subir logo_file o actualizar formato_prerevision_version",
        )

    if logo_file is not None:
        tenant.logo_calidad_url = save_tenant_logo_upload(logo_file)
    elif (logo_url or "").strip():
        tenant.logo_calidad_url = normalize_external_logo_url((logo_url or "").strip())

    if version_payload_provided:
        version_clean = (formato_prerevision_version or "").strip()
        if len(version_clean) > 50:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="formato_prerevision_version no puede superar 50 caracteres",
            )
        tenant.formato_prerevision_version = version_clean or None

    tenant.updated_at = _now_naive()
    db.commit()
    db.refresh(tenant)
    return _logo_calidad_response(tenant)


@router.delete("/logo-calidad", response_model=QualityTenantLogoResponse)
def clear_quality_logo_config(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    _require_logo_calidad_admin(current_user)
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")
    tenant.logo_calidad_url = None
    tenant.updated_at = _now_naive()
    db.commit()
    db.refresh(tenant)
    return _logo_calidad_response(tenant)


@router.put("/formato-prerevision-textos", response_model=QualityTenantLogoResponse)
def update_formato_prerevision_textos(
    payload: FormatoPrerevisionTextosUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    _require_logo_calidad_admin(current_user)
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")
    if payload.condiciones is None and payload.politica_datos is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes enviar las condiciones contractuales o la política de datos.",
        )

    try:
        if payload.condiciones is not None:
            tenant.formato_prerevision_condiciones = (
                normalizar_texto_legal(payload.condiciones, campo="Las condiciones contractuales") or None
            )
        if payload.politica_datos is not None:
            tenant.formato_prerevision_politica_datos = (
                normalizar_texto_legal(payload.politica_datos, campo="La política de datos") or None
            )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    tenant.updated_at = _now_naive()
    condiciones, politica = textos_tenant(tenant)
    db.add(
        AuditLog(
            action=AuditAction.UPDATE_FORMATO_PREREVISION.value,
            description="Actualización de textos legales del formato de pre-revisión",
            usuario_id=current_user.id,
            usuario_email=current_user.email,
            usuario_nombre=current_user.nombre_completo,
            usuario_rol=current_user.rol.value if hasattr(current_user.rol, "value") else str(current_user.rol),
            ip_address=_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
            extra_data={
                "condiciones_len": len(condiciones),
                "politica_len": len(politica),
                "usa_condiciones_propias": bool(condiciones),
                "usa_politica_propia": bool(politica),
            },
        )
    )
    db.commit()
    db.refresh(tenant)
    return _logo_calidad_response(tenant)


@router.post("/formato-prerevision-textos/preview")
def preview_formato_prerevision_textos(
    payload: FormatoPrerevisionPreviewRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    _require_logo_calidad_admin(current_user)
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant no encontrado")

    try:
        condiciones = (
            normalizar_texto_legal(payload.condiciones, campo="Las condiciones contractuales")
            if payload.condiciones is not None
            else (tenant.formato_prerevision_condiciones or "")
        )
        politica = (
            normalizar_texto_legal(payload.politica_datos, campo="La política de datos")
            if payload.politica_datos is not None
            else (tenant.formato_prerevision_politica_datos or "")
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    condiciones = aplicar_marcadores(condiciones, tenant)
    politica = aplicar_marcadores(politica, tenant)
    tenant_nombre = (tenant.nombre_comercial or tenant.nombre or "CDASOFT").strip()
    pdf_bytes = generar_recepcion_formato_extra_pdf(
        tenant_nombre=tenant_nombre,
        tenant_nit=tenant.nit_cda,
        tenant_logo_url=(tenant.logo_calidad_url or tenant.logo_url),
        tenant_color_primario=tenant.color_primario,
        tenant_color_secundario=tenant.color_secundario,
        placa="ABC123",
        tipo_vehiculo="liviano_particular",
        cliente_nombre="CLIENTE DE VISTA PREVIA",
        cliente_documento="00000000",
        cliente_telefono=None,
        cliente_email=None,
        fecha_registro=None,
        inspecciona_motocarro=tenant_inspecciona_motocarro(tenant),
        condiciones_contractuales=condiciones or None,
        politica_datos=politica or None,
        formato_extra={
            "version": (tenant.formato_prerevision_version or "").strip() or "RTM-01-FR v13",
            "autorizaciones_datos": {
                "contacto_fuerza_comercial": "si",
                "contacto_encuestas_confirmacion": "si",
                "contacto_recordatorio_rtm_soat": "si",
            },
        },
    )
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="vista_previa_prerevision.pdf"'},
    )


@router.post("/process-pending")
def process_pending_quality_invites(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    # Acción manual del módulo Calidad: forzar envío inmediato de pendientes.
    sent = process_due_quality_invites(db, tenant_id=current_user.tenant_id, limit=100, force_send=True)
    return {"processed": sent}


@router.get("/summary", response_model=QualitySummaryResponse)
def get_quality_summary(
    sucursal_id: str | None = Query(default=None, description="Filtrar por sede (gerente/contador)"),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    process_due_quality_invites(db, tenant_id=current_user.tenant_id, limit=100)

    sid = _parse_calidad_sucursal_id_param(sucursal_id) if _calidad_puede_elegir_sede(current_user) else None

    q_inv = (
        db.query(QualitySurveyInvite)
        .filter(QualitySurveyInvite.tenant_id == current_user.tenant_id)
        .order_by(QualitySurveyInvite.created_at.desc())
    )
    q_inv = _apply_calidad_sede_filter(q_inv, db, current_user, sid, active_sucursal_id)
    invites = q_inv.all()
    invite_ids = [invite.id for invite in invites]
    responses = (
        db.query(QualitySurveyResponse)
        .filter(QualitySurveyResponse.invite_id.in_(invite_ids))
        .all()
        if invite_ids
        else []
    )
    response_count = len(responses)
    pending_count = sum(1 for invite in invites if invite.status in {"pending", "sent"})
    average = round(mean([resp.experiencia_global for resp in responses]), 2) if responses else 0.0
    response_rate = round((response_count / len(invites)) * 100, 2) if invites else 0.0

    return QualitySummaryResponse(
        total_invitaciones=len(invites),
        total_respondidas=response_count,
        total_pendientes=pending_count,
        promedio_general=average,
        tasa_respuesta=response_rate,
    )


def _avg_or_zero(values: list[float | int]) -> float:
    return round(float(mean(values)), 2) if values else 0.0


def _response_is_riesgo(resp: QualitySurveyResponse) -> bool:
    return int(resp.experiencia_global) <= 2 or int(resp.recomendar_cda) <= 2


def _response_promedio_9(resp: QualitySurveyResponse) -> float:
    vals = [
        resp.facilidad_agendar_cita,
        resp.tiempo_espera_revision,
        resp.amabilidad_recepcion_caja,
        resp.limpieza_instalaciones,
        resp.amenidades_cda,
        resp.claridad_resultados_revision,
        resp.confianza_diagnostico_tecnico,
        resp.recomendar_cda,
        resp.experiencia_global,
    ]
    return round(float(mean(vals)), 2)


def _response_canal(
    resp: QualitySurveyResponse, invite: QualitySurveyInvite | None
) -> str:
    """Canal de captura: mostrador (en CDA) o correo (enlace del email)."""
    stored = (getattr(resp, "canal_respuesta", None) or "").strip().lower()
    if stored in {"mostrador", "correo"}:
        return stored
    # Histórico sin columna: si el correo ya se había enviado, asumimos canal correo.
    if invite is not None and invite.sent_at is not None:
        return "correo"
    return "mostrador"


@router.get("/satisfaction", response_model=QualitySatisfactionListResponse)
def get_quality_satisfaction(
    sucursal_id: str | None = Query(default=None, description="Filtrar por sede (gerente/contador)"),
    days_window: int | None = Query(
        default=30,
        ge=1,
        le=365,
        description="Ventana en días sobre responded_at (None=histórico completo si se omite con all=1)",
    ),
    all_time: bool = Query(default=False, description="Si true, ignora days_window"),
    solo_riesgo: bool = Query(default=False, description="Solo respuestas en riesgo"),
    search: str | None = Query(default=None, max_length=120),
    skip: int = Query(default=0, ge=0, le=500_000),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    """
    Vista gerencial de satisfacción: KPIs, dimensiones y lista priorizable de riesgos.
    No altera el formulario ni la escala 1-5 de la encuesta.
    """
    sid = _parse_calidad_sucursal_id_param(sucursal_id) if _calidad_puede_elegir_sede(current_user) else None

    q_inv = db.query(QualitySurveyInvite).filter(
        QualitySurveyInvite.tenant_id == current_user.tenant_id,
        QualitySurveyInvite.status == "responded",
    )
    q_inv = _apply_calidad_sede_filter(q_inv, db, current_user, sid, active_sucursal_id)
    invites = q_inv.all()
    invite_by_id = {inv.id: inv for inv in invites}
    invite_ids = list(invite_by_id.keys())

    responses: list[QualitySurveyResponse] = []
    if invite_ids:
        responses = (
            db.query(QualitySurveyResponse)
            .filter(QualitySurveyResponse.invite_id.in_(invite_ids))
            .all()
        )

    now = _now_naive()
    ventana = None if all_time else int(days_window or 30)
    cutoff = None
    if ventana is not None:
        cutoff = now - timedelta(days=ventana)
    cutoff_7d = now - timedelta(days=7)

    def _responded_at(inv: QualitySurveyInvite | None, resp: QualitySurveyResponse) -> datetime | None:
        return (inv.responded_at if inv else None) or resp.created_at

    scoped: list[tuple[QualitySurveyInvite, QualitySurveyResponse]] = []
    for resp in responses:
        inv = invite_by_id.get(resp.invite_id)
        if not inv:
            continue
        responded = _responded_at(inv, resp)
        if cutoff is not None and responded is not None and responded < cutoff:
            continue
        scoped.append((inv, resp))

    en_riesgo = sum(1 for _, r in scoped if _response_is_riesgo(r))
    en_riesgo_7d = 0
    for inv, resp in scoped:
        if not _response_is_riesgo(resp):
            continue
        responded = _responded_at(inv, resp)
        if responded is not None and responded >= cutoff_7d:
            en_riesgo_7d += 1

    total_resp = len(scoped)
    pct_insat = round((en_riesgo / total_resp) * 100, 2) if total_resp else 0.0
    promedio_exp = _avg_or_zero([r.experiencia_global for _, r in scoped])
    promedio_comp = _avg_or_zero([_response_promedio_9(r) for _, r in scoped])
    respondidas_mostrador = sum(1 for inv, r in scoped if _response_canal(r, inv) == "mostrador")
    respondidas_correo = sum(1 for inv, r in scoped if _response_canal(r, inv) == "correo")

    promoters = sum(1 for _, r in scoped if int(r.recomendar_cda) >= 4)
    detractors = sum(1 for _, r in scoped if int(r.recomendar_cda) <= 2)
    nps = round(((promoters - detractors) / total_resp) * 100, 2) if total_resp else 0.0

    dimensiones = QualitySatisfactionDimensionAverages(
        atencion=_avg_or_zero(
            [r.facilidad_agendar_cita for _, r in scoped] + [r.amabilidad_recepcion_caja for _, r in scoped]
        ),
        operacion=_avg_or_zero(
            [r.tiempo_espera_revision for _, r in scoped]
            + [r.claridad_resultados_revision for _, r in scoped]
            + [r.confianza_diagnostico_tecnico for _, r in scoped]
        ),
        instalaciones=_avg_or_zero(
            [r.limpieza_instalaciones for _, r in scoped] + [r.amenidades_cda for _, r in scoped]
        ),
        lealtad=_avg_or_zero(
            [r.recomendar_cda for _, r in scoped] + [r.experiencia_global for _, r in scoped]
        ),
    )

    # Lista: prioriza riesgos, luego peor experiencia, luego más reciente
    q_term = (search or "").strip().lower()
    listed = scoped
    if solo_riesgo:
        listed = [(i, r) for i, r in listed if _response_is_riesgo(r)]
    if q_term:
        listed = [
            (i, r)
            for i, r in listed
            if q_term in (i.cliente_nombre or "").lower()
            or q_term in (i.placa or "").lower()
            or q_term in (i.cliente_email or "").lower()
            or q_term in (i.cliente_celular or "").lower()
            or q_term in (i.sucursal_nombre or "").lower()
            or q_term in (r.comentario or "").lower()
        ]

    def _sort_key(pair: tuple[QualitySurveyInvite, QualitySurveyResponse]):
        inv, resp = pair
        responded = _responded_at(inv, resp)
        ts = responded.timestamp() if responded is not None else 0.0
        return (
            0 if _response_is_riesgo(resp) else 1,
            int(resp.experiencia_global),
            int(resp.recomendar_cda),
            -ts,
        )

    listed.sort(key=_sort_key)
    total = len(listed)
    page = listed[skip : skip + limit]

    items: list[QualitySatisfactionItem] = []
    for inv, resp in page:
        items.append(
            QualitySatisfactionItem(
                invite_id=str(inv.id),
                response_id=str(resp.id),
                cliente_nombre=inv.cliente_nombre,
                cliente_email=inv.cliente_email,
                cliente_celular=inv.cliente_celular,
                sucursal_nombre=inv.sucursal_nombre,
                placa=inv.placa,
                tipo_vehiculo=inv.tipo_vehiculo,
                responded_at=_responded_at(inv, resp),
                experiencia_global=int(resp.experiencia_global),
                recomendar_cda=int(resp.recomendar_cda),
                promedio_9=_response_promedio_9(resp),
                en_riesgo=_response_is_riesgo(resp),
                canal_respuesta=_response_canal(resp, inv),
                comentario=resp.comentario,
                facilidad_agendar_cita=int(resp.facilidad_agendar_cita),
                tiempo_espera_revision=int(resp.tiempo_espera_revision),
                amabilidad_recepcion_caja=int(resp.amabilidad_recepcion_caja),
                limpieza_instalaciones=int(resp.limpieza_instalaciones),
                amenidades_cda=int(resp.amenidades_cda),
                claridad_resultados_revision=int(resp.claridad_resultados_revision),
                confianza_diagnostico_tecnico=int(resp.confianza_diagnostico_tecnico),
                cajero_nombre=inv.cajero_nombre,
                recepcionista_nombre=inv.recepcionista_nombre,
            )
        )

    summary = QualitySatisfactionSummaryResponse(
        total_respondidas=total_resp,
        en_riesgo=en_riesgo,
        en_riesgo_7d=en_riesgo_7d,
        pct_insatisfaccion=pct_insat,
        promedio_experiencia_global=promedio_exp,
        promedio_compuesto=promedio_comp,
        nps_recomendar=nps,
        respondidas_mostrador=respondidas_mostrador,
        respondidas_correo=respondidas_correo,
        dimensiones=dimensiones,
        ventana_dias=ventana,
    )
    return QualitySatisfactionListResponse(summary=summary, items=items, total=total)


@router.get("/invites", response_model=QualityInviteListResponse)
def list_quality_invites(
    status_filter: str | None = None,
    sucursal_id: str | None = Query(default=None, description="Filtrar por sede (gerente/contador)"),
    search: str | None = Query(
        default=None,
        description="Buscar en cliente, placa, correo, celular o sede",
        max_length=120,
    ),
    skip: int = Query(default=0, ge=0, le=500_000),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    process_due_quality_invites(db, tenant_id=current_user.tenant_id, limit=100)

    sid = _parse_calidad_sucursal_id_param(sucursal_id) if _calidad_puede_elegir_sede(current_user) else None

    query = db.query(QualitySurveyInvite).filter(QualitySurveyInvite.tenant_id == current_user.tenant_id)
    query = _apply_calidad_sede_filter(query, db, current_user, sid, active_sucursal_id)
    if status_filter:
        query = query.filter(QualitySurveyInvite.status == status_filter.strip().lower())
    q_term = (search or "").strip()
    if q_term:
        like = f"%{q_term}%"
        query = query.filter(
            or_(
                QualitySurveyInvite.cliente_nombre.ilike(like),
                QualitySurveyInvite.placa.ilike(like),
                QualitySurveyInvite.cliente_email.ilike(like),
                QualitySurveyInvite.cliente_celular.ilike(like),
                QualitySurveyInvite.sucursal_nombre.ilike(like),
            )
        )

    total = query.count()
    invites = (
        query.order_by(QualitySurveyInvite.created_at.desc()).offset(skip).limit(limit).all()
    )
    invite_ids = [invite.id for invite in invites]
    vehiculo_ids = [invite.vehiculo_id for invite in invites if invite.vehiculo_id is not None]
    responses = (
        db.query(QualitySurveyResponse)
        .filter(QualitySurveyResponse.invite_id.in_(invite_ids))
        .all()
        if invite_ids
        else []
    )
    vehiculos = (
        db.query(VehiculoProceso)
        .filter(VehiculoProceso.tenant_id == current_user.tenant_id, VehiculoProceso.id.in_(vehiculo_ids))
        .all()
        if vehiculo_ids
        else []
    )
    response_map = {str(resp.invite_id): resp for resp in responses}
    vehiculo_map = {str(v.id): v for v in vehiculos}
    entregador_ids = {
        v.certificado_entregado_por
        for v in vehiculos
        if getattr(v, "certificado_entregado_por", None) is not None
    }
    entregador_map: dict[str, str] = {}
    if entregador_ids:
        users = db.query(Usuario).filter(Usuario.id.in_(list(entregador_ids))).all()
        entregador_map = {str(u.id): u.nombre_completo for u in users}

    items = [
        _invite_to_item(
            invite,
            response_map.get(str(invite.id)),
            vehiculo_map.get(str(invite.vehiculo_id)) if invite.vehiculo_id else None,
            entregador_map.get(str(vehiculo_map.get(str(invite.vehiculo_id)).certificado_entregado_por))
            if invite.vehiculo_id and vehiculo_map.get(str(invite.vehiculo_id))
            and vehiculo_map.get(str(invite.vehiculo_id)).certificado_entregado_por
            else None,
            _correccion_cierre_disponible(
                db,
                tenant_id=current_user.tenant_id,
                vehiculo=vehiculo_map.get(str(invite.vehiculo_id)) if invite.vehiculo_id else None,
            ),
        )
        for invite in invites
    ]
    return QualityInviteListResponse(items=items, total=total)


@router.get("/invites/{invite_id}", response_model=QualityInviteDetailResponse)
def get_quality_invite_detail(
    invite_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    invite = (
        db.query(QualitySurveyInvite)
        .filter(QualitySurveyInvite.id == invite_id, QualitySurveyInvite.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")

    if not _calidad_invite_visible_for_user(invite, current_user, active_sucursal_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")

    response = db.query(QualitySurveyResponse).filter(QualitySurveyResponse.invite_id == invite.id).first()
    vehiculo = None
    entregador_nombre = None
    if invite.vehiculo_id:
        vehiculo = (
            db.query(VehiculoProceso)
            .filter(
                VehiculoProceso.id == invite.vehiculo_id,
                VehiculoProceso.tenant_id == current_user.tenant_id,
            )
            .first()
        )
        if vehiculo and vehiculo.certificado_entregado_por:
            entregador = db.query(Usuario).filter(Usuario.id == vehiculo.certificado_entregado_por).first()
            entregador_nombre = entregador.nombre_completo if entregador else None

    base = _invite_to_item(
        invite,
        response,
        vehiculo,
        entregador_nombre,
        _correccion_cierre_disponible(db, tenant_id=current_user.tenant_id, vehiculo=vehiculo),
    )
    return QualityInviteDetailResponse(
        **base.model_dump(),
        facilidad_agendar_cita=response.facilidad_agendar_cita if response else None,
        tiempo_espera_revision=response.tiempo_espera_revision if response else None,
        amabilidad_recepcion_caja=response.amabilidad_recepcion_caja if response else None,
        limpieza_instalaciones=response.limpieza_instalaciones if response else None,
        amenidades_cda=response.amenidades_cda if response else None,
        claridad_resultados_revision=response.claridad_resultados_revision if response else None,
        confianza_diagnostico_tecnico=response.confianza_diagnostico_tecnico if response else None,
        recomendar_cda=response.recomendar_cda if response else None,
        cajero_nombre=invite.cajero_nombre,
        recepcionista_nombre=invite.recepcionista_nombre,
    )


@router.get("/public/{token}", response_model=QualityPublicSurveyInfo)
def get_public_quality_survey(token: str, db: Session = Depends(get_db)):
    invite = db.query(QualitySurveyInvite).filter(QualitySurveyInvite.response_token == token).first()
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enlace inválido")

    tenant = db.query(Tenant).filter(Tenant.id == invite.tenant_id).first()
    now = _now_naive()
    already_answered = invite.responded_at is not None or invite.status == "responded"
    expired = now > invite.expires_at
    return QualityPublicSurveyInfo(
        token_valid=not expired,
        already_answered=already_answered,
        expired=expired,
        invite_id=str(invite.id),
        nombre_cda=(
            tenant.nombre_comercial if tenant and tenant.nombre_comercial else (tenant.nombre if tenant else "CDASOFT")
        ),
        logo_url=tenant.logo_url if tenant else None,
        color_primario=tenant.color_primario if tenant and tenant.color_primario else "#2563eb",
        color_secundario=tenant.color_secundario if tenant and tenant.color_secundario else "#0f172a",
        cliente_nombre=invite.cliente_nombre,
        placa=invite.placa,
        tipo_vehiculo=invite.tipo_vehiculo,
    )


@router.post("/public/{token}/submit")
def submit_public_quality_survey(
    token: str,
    payload: QualityPublicSurveySubmitRequest,
    db: Session = Depends(get_db),
):
    invite = db.query(QualitySurveyInvite).filter(QualitySurveyInvite.response_token == token).first()
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enlace inválido")

    now = _now_naive()
    if now > invite.expires_at:
        invite.status = "expired"
        invite.updated_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El enlace ha expirado")

    existing = db.query(QualitySurveyResponse).filter(QualitySurveyResponse.invite_id == invite.id).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Esta encuesta ya fue respondida")

    _persist_quality_survey_response(db, invite, payload, now, canal_respuesta="correo")
    db.commit()
    return {"success": True, "message": "Gracias por compartir tu experiencia."}


@router.post("/invites/{invite_id}/submit-in-person")
def submit_in_person_quality_survey(
    invite_id: str,
    payload: QualityPublicSurveySubmitRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    """Registra la encuesta en el CDA; anula el envío automático por correo si aún no se había enviado."""
    try:
        invite_uuid = uuid.UUID(invite_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Identificador inválido") from exc

    invite = (
        db.query(QualitySurveyInvite)
        .filter(QualitySurveyInvite.id == invite_uuid, QualitySurveyInvite.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")

    if not _calidad_invite_visible_for_user(invite, current_user, active_sucursal_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")

    now = _now_naive()
    if now > invite.expires_at:
        invite.status = "expired"
        invite.updated_at = now
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El plazo de esta encuesta ha vencido")

    if invite.status == "responded":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Esta encuesta ya fue respondida")

    if invite.status not in _IN_PERSON_SUBMIT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se puede registrar la encuesta en este estado",
        )

    existing = db.query(QualitySurveyResponse).filter(QualitySurveyResponse.invite_id == invite.id).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Esta encuesta ya fue respondida")

    _persist_quality_survey_response(db, invite, payload, now, canal_respuesta="mostrador")
    db.commit()
    return {"success": True, "message": "Encuesta registrada. No se enviará correo si aún estaba pendiente."}


@router.post("/invites/{invite_id}/mark-certificate-delivered", response_model=MarkCertificateDeliveredResponse)
def mark_certificate_delivered(
    invite_id: str,
    payload: MarkCertificateDeliveredRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    try:
        invite_uuid = uuid.UUID(invite_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Identificador inválido") from exc

    invite = (
        db.query(QualitySurveyInvite)
        .filter(QualitySurveyInvite.id == invite_uuid, QualitySurveyInvite.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")
    if not _calidad_invite_visible_for_user(invite, current_user, active_sucursal_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")
    if not invite.vehiculo_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitación sin vehículo asociado")

    vehiculo = (
        db.query(VehiculoProceso)
        .filter(
            VehiculoProceso.id == invite.vehiculo_id,
            VehiculoProceso.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not vehiculo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehículo no encontrado")

    if vehiculo.revision_cierre_resultado in {"aprobado", "rechazado", "informe"}:
        entregador_nombre = "Usuario"
        if vehiculo.certificado_entregado_por:
            entregador = db.query(Usuario).filter(Usuario.id == vehiculo.certificado_entregado_por).first()
            if entregador and entregador.nombre_completo:
                entregador_nombre = entregador.nombre_completo
        return MarkCertificateDeliveredResponse(
            success=True,
            vehiculo_id=str(vehiculo.id),
            resultado=vehiculo.revision_cierre_resultado,
            certificado_entregado_at=vehiculo.certificado_entregado_at,
            certificado_entregado_por=entregador_nombre if vehiculo.certificado_entregado_at else None,
            observacion=vehiculo.revision_cierre_observacion,
            message="Este servicio ya tiene un cierre de resultado registrado.",
        )

    if vehiculo.estado == EstadoVehiculo.REGISTRADO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El vehículo aún no está cobrado; no se puede marcar entrega de certificado.",
        )

    now = _now_naive()
    resultado = payload.resultado
    observacion = (payload.observacion or "").strip() or None
    es_peritaje_cierre = _es_peritaje(getattr(vehiculo, "servicio", None))
    if es_peritaje_cierre:
        if resultado != "informe":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El peritaje se cierra con el informe. No lleva aprobado ni rechazado.",
            )
        if not observacion:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La observación es obligatoria al entregar el informe de peritaje.",
            )
    elif resultado == "informe":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El informe solo cierra un peritaje.",
        )
    if resultado == "rechazado" and not observacion:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La observación es obligatoria cuando el resultado es rechazado.",
        )

    vehiculo.revision_cierre_resultado = resultado
    vehiculo.revision_cierre_observacion = observacion
    vehiculo.revision_cierre_at = now
    vehiculo.revision_cierre_por = current_user.id
    if resultado == "informe":
        vehiculo.estado = EstadoVehiculo.COMPLETADO
        vehiculo.certificado_entregado_at = now
        vehiculo.certificado_entregado_por = current_user.id
    elif resultado == "aprobado":
        vehiculo.estado = EstadoVehiculo.APROBADO
        vehiculo.certificado_entregado_at = now
        vehiculo.certificado_entregado_por = current_user.id
        # RTM anual: activar recordatorio solo con cierre aprobado/completado.
        try:
            schedule_rtm_renewal_reminder_for_vehicle(db, vehiculo)
        except Exception as reminder_exc:
            print(f"[WARN] No se pudo programar recordatorio RTM tras cierre aprobado: {reminder_exc}")
    else:
        vehiculo.estado = EstadoVehiculo.RECHAZADO
        vehiculo.certificado_entregado_at = None
        vehiculo.certificado_entregado_por = None
        try:
            disable_rtm_renewal_reminder_for_vehicle(
                db,
                vehiculo,
                reason="Cierre rechazado: se cancela recordatorio anual",
            )
        except Exception as reminder_exc:
            print(f"[WARN] No se pudo desactivar recordatorio RTM tras cierre rechazado: {reminder_exc}")
    db.commit()
    db.refresh(vehiculo)

    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    correo_nota = ""
    if resultado == "informe":
        cliente_email = (vehiculo.cliente_email or "").strip().lower()
        if not cliente_email:
            correo_nota = " El cliente no tiene correo; el informe quedó cerrado igual."
        else:
            try:
                nombre_cda = (getattr(tenant, "nombre_comercial", None) or getattr(tenant, "nombre", None) or "el CDA")
                sent = enviar_email(
                    cliente_email,
                    f"Gracias por tu peritaje - {nombre_cda}",
                    generar_email_peritaje_informe(nombre_cda, vehiculo.placa or ""),
                )
                correo_nota = (
                    " Se envió el correo de agradecimiento."
                    if sent
                    else " No se pudo enviar el correo; el informe quedó cerrado."
                )
            except Exception as email_exc:
                print(f"[WARN] Correo de peritaje no enviado: {email_exc}")
                correo_nota = " No se pudo enviar el correo; el informe quedó cerrado."
    else:
        _notificar_resultado_inspeccion_cliente(
            db,
            tenant=tenant,
            vehiculo=vehiculo,
            resultado=resultado,
            observacion=observacion or "",
        )

    if resultado == "informe":
        message = f"Informe de peritaje entregado.{correo_nota}"
    elif resultado == "aprobado":
        message = "Resultado registrado: aprobado y certificado entregado."
    else:
        message = "Resultado registrado: rechazado (sin entrega de certificado)."

    return MarkCertificateDeliveredResponse(
        success=True,
        vehiculo_id=str(vehiculo.id),
        resultado=resultado,
        certificado_entregado_at=vehiculo.certificado_entregado_at,
        certificado_entregado_por=(
            current_user.nombre_completo if resultado in {"aprobado", "informe"} else None
        ),
        observacion=observacion,
        message=message,
    )


@router.post(
    "/invites/{invite_id}/corregir-cierre-resultado",
    response_model=CorrectInspectionResultResponse,
)
def corregir_cierre_resultado(
    invite_id: str,
    payload: CorrectInspectionResultRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
    active_sucursal_id: uuid.UUID = Depends(get_active_sucursal_id),
):
    if current_user.rol not in (RolEnum.GERENTE, RolEnum.ADMINISTRADOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo administradores pueden corregir el resultado de inspección.",
        )

    try:
        invite_uuid = uuid.UUID(invite_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Identificador inválido") from exc

    invite = (
        db.query(QualitySurveyInvite)
        .filter(QualitySurveyInvite.id == invite_uuid, QualitySurveyInvite.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")
    if not _calidad_invite_visible_for_user(invite, current_user, active_sucursal_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitación no encontrada")
    if not invite.vehiculo_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitación sin vehículo asociado")

    vehiculo = (
        db.query(VehiculoProceso)
        .filter(
            VehiculoProceso.id == invite.vehiculo_id,
            VehiculoProceso.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not vehiculo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehículo no encontrado")

    if _es_peritaje(getattr(vehiculo, "servicio", None)) or (
        (vehiculo.revision_cierre_resultado or "").strip().lower() == "informe"
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El informe de peritaje no se corrige como aprobado o rechazado.",
        )

    resultado_anterior = _resolver_resultado_cierre_actual(vehiculo)
    if resultado_anterior not in {"aprobado", "rechazado"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se puede corregir un cierre registrado como aprobado o rechazado.",
        )

    if vehiculo.estado == EstadoVehiculo.REGISTRADO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El vehículo aún no está cobrado; use el cierre normal de inspección.",
        )

    motivo = payload.motivo.strip()
    resultado_nuevo = "rechazado" if resultado_anterior == "aprobado" else "aprobado"
    origen = _resolve_reinspeccion_origen(db, tenant_id=current_user.tenant_id, vehiculo=vehiculo)
    now = _now_naive()
    vence_correccion = origen.fecha_registro + timedelta(days=REINSPECCION_VENTANA_DIAS)
    if now > vence_correccion:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"La ventana de corrección venció ({REINSPECCION_VENTANA_DIAS} días "
                "desde el primer intento de reinspección)."
            ),
        )

    before_snapshot = {
        "estado": vehiculo.estado.value if hasattr(vehiculo.estado, "value") else str(vehiculo.estado),
        "revision_cierre_resultado": vehiculo.revision_cierre_resultado,
        "revision_cierre_observacion": vehiculo.revision_cierre_observacion,
        "certificado_entregado_at": vehiculo.certificado_entregado_at.isoformat()
        if vehiculo.certificado_entregado_at
        else None,
    }

    if resultado_anterior == "rechazado":
        pending_registro = _find_pending_registro_for_plate(
            db,
            tenant_id=current_user.tenant_id,
            placa=vehiculo.placa,
            exclude_vehiculo_id=vehiculo.id,
            tipo_vehiculo=getattr(vehiculo, "tipo_vehiculo", None),
        )
        if pending_registro:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Existe un registro pendiente en Caja para esta placa. "
                    "Regulariza o cancela ese pendiente antes de corregir a aprobado."
                ),
            )

    vehiculo.revision_cierre_resultado = resultado_nuevo
    vehiculo.revision_cierre_observacion = motivo
    vehiculo.revision_cierre_at = now
    vehiculo.revision_cierre_por = current_user.id
    synced_pending = None
    if resultado_nuevo == "rechazado":
        vehiculo.estado = EstadoVehiculo.RECHAZADO
        vehiculo.certificado_entregado_at = None
        vehiculo.certificado_entregado_por = None
        try:
            disable_rtm_renewal_reminder_for_vehicle(
                db,
                vehiculo,
                reason="Corrección a rechazado: se cancela recordatorio anual",
            )
        except Exception as reminder_exc:
            print(f"[WARN] No se pudo desactivar recordatorio RTM tras corrección de cierre: {reminder_exc}")
        if payload.sincronizar_reintento_pendiente:
            synced_pending = _sync_pending_reinspeccion_registro(
                db,
                tenant_id=current_user.tenant_id,
                origen=vehiculo,
            )
    else:
        vehiculo.estado = EstadoVehiculo.APROBADO
        vehiculo.certificado_entregado_at = now
        vehiculo.certificado_entregado_por = current_user.id
        try:
            schedule_rtm_renewal_reminder_for_vehicle(db, vehiculo)
        except Exception as reminder_exc:
            print(f"[WARN] No se pudo programar recordatorio RTM tras corrección a aprobado: {reminder_exc}")

    _audit_inspection_correction(
        db,
        current_user=current_user,
        request=request,
        vehiculo=vehiculo,
        resultado_anterior=resultado_anterior,
        resultado_nuevo=resultado_nuevo,
        motivo=motivo,
        synced_pending=synced_pending,
        before_snapshot=before_snapshot,
    )
    db.commit()
    db.refresh(vehiculo)

    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    _notificar_resultado_inspeccion_cliente(
        db,
        tenant=tenant,
        vehiculo=vehiculo,
        resultado=resultado_nuevo,
        observacion=motivo,
        asunto_rechazo=(
            f"Corrección resultado preventiva - {vehiculo.placa} - {_nombre_cda(tenant)}"
            if _es_servicio_preventiva(getattr(vehiculo, "tipo_vehiculo", None))
            else f"Corrección resultado RTM - {vehiculo.placa} - {_nombre_cda(tenant)}"
        ),
    )

    if resultado_nuevo == "rechazado" and synced_pending:
        message = (
            f"Resultado corregido a rechazado. Se actualizó el reintento pendiente en Caja "
            f"({synced_pending.placa}) a $0."
        )
    elif resultado_nuevo == "rechazado":
        message = (
            "Resultado corregido a rechazado. No se encontró un registro pendiente en Caja para sincronizar."
        )
    else:
        message = (
            "Resultado corregido a aprobado y certificado marcado como entregado."
        )

    return CorrectInspectionResultResponse(
        success=True,
        vehiculo_id=str(vehiculo.id),
        placa=vehiculo.placa or "",
        resultado_anterior=resultado_anterior,
        resultado_nuevo=resultado_nuevo,
        reintento_sincronizado=synced_pending is not None,
        reintento_vehiculo_id=str(synced_pending.id) if synced_pending else None,
        message=message,
    )


@router.get("/rtm-reminders/summary", response_model=RTMReminderSummary)
def get_rtm_reminders_summary(
    days_window: int = 30,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    if days_window not in RTM_DAYS_WINDOWS:
        days_window = 30
    now = _now_naive()
    horizon = now + timedelta(days=45)
    rows = (
        db.query(RTMRenewalReminder)
        .filter(RTMRenewalReminder.tenant_id == current_user.tenant_id)
        .filter(RTMRenewalReminder.status != "cancelled")
        .filter(RTMRenewalReminder.next_due_at >= now)
        .filter(RTMRenewalReminder.next_due_at <= horizon)
        .all()
    )
    due_45d = len(rows)
    due_30d = sum(1 for row in rows if row.next_due_at <= now + timedelta(days=30))
    due_15d = sum(1 for row in rows if row.next_due_at <= now + timedelta(days=15))
    due_8d = sum(1 for row in rows if row.next_due_at <= now + timedelta(days=8))
    window_rows = [row for row in rows if row.next_due_at <= now + timedelta(days=days_window)]
    total_upcoming = len(window_rows)
    no_management = sum(1 for row in window_rows if (row.commercial_status or "pendiente") == "pendiente")
    managed_count = sum(1 for row in window_rows if (row.commercial_status or "pendiente") != "pendiente")
    agendados = sum(1 for row in window_rows if (row.commercial_status or "") == "agendado")
    conversion = round((agendados / total_upcoming) * 100, 2) if total_upcoming else 0.0
    return RTMReminderSummary(
        total_upcoming=total_upcoming,
        due_45d=due_45d,
        due_30d=due_30d,
        due_15d=due_15d,
        due_8d=due_8d,
        no_management=no_management,
        managed_count=managed_count,
        agendados=agendados,
        conversion_agendado_pct=conversion,
    )


@router.get("/rtm-reminders", response_model=list[RTMReminderItem])
def list_rtm_reminders(
    days_window: int = 30,
    commercial_status: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    if days_window not in RTM_DAYS_WINDOWS:
        days_window = 30
    now = _now_naive()
    upper = now + timedelta(days=days_window)
    query = (
        db.query(RTMRenewalReminder)
        .filter(RTMRenewalReminder.tenant_id == current_user.tenant_id)
        .filter(RTMRenewalReminder.status != "cancelled")
        .filter(RTMRenewalReminder.next_due_at >= now)
        .filter(RTMRenewalReminder.next_due_at <= upper)
    )
    if commercial_status and commercial_status.strip().lower() != "todos":
        query = query.filter(RTMRenewalReminder.commercial_status == commercial_status.strip().lower())
    rows = query.order_by(RTMRenewalReminder.next_due_at.asc()).limit(500).all()

    if search:
        q = search.strip().lower()
        rows = [
            row
            for row in rows
            if q in (row.cliente_nombre or "").lower()
            or q in (row.placa or "").lower()
            or q in (row.cliente_celular or "").lower()
            or q in (row.cliente_email or "").lower()
        ]
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    nombre_cda = (
        tenant.nombre_comercial
        if tenant and tenant.nombre_comercial
        else (tenant.nombre if tenant else "CDASOFT")
    )
    agendamiento_url = (
        f"{settings.FRONTEND_URL.rstrip('/')}/agendar/{tenant.slug}"
        if tenant and tenant.slug
        else None
    )
    return [_to_rtm_item(row, now, agendamiento_url, nombre_cda) for row in rows]


@router.patch("/rtm-reminders/{reminder_id}", response_model=RTMReminderItem)
def update_rtm_reminder_commercial(
    reminder_id: str,
    payload: RTMReminderCommercialUpdateRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    reminder = (
        db.query(RTMRenewalReminder)
        .filter(RTMRenewalReminder.id == reminder_id, RTMRenewalReminder.tenant_id == current_user.tenant_id)
        .first()
    )
    if not reminder:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recordatorio no encontrado")

    reminder.commercial_status = payload.commercial_status.strip().lower()
    reminder.commercial_notes = (payload.commercial_notes or "").strip() or None
    reminder.assigned_to_name = (payload.assigned_to_name or "").strip() or None
    reminder.next_contact_at = payload.next_contact_at
    reminder.last_management_at = _now_naive()
    reminder.last_management_channel = "manual_update"
    reminder.management_count = int(reminder.management_count or 0) + 1
    reminder.updated_at = _now_naive()
    db.commit()
    db.refresh(reminder)
    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    nombre_cda = (
        tenant.nombre_comercial
        if tenant and tenant.nombre_comercial
        else (tenant.nombre if tenant else "CDASOFT")
    )
    agendamiento_url = (
        f"{settings.FRONTEND_URL.rstrip('/')}/agendar/{tenant.slug}"
        if tenant and tenant.slug
        else None
    )
    return _to_rtm_item(reminder, _now_naive(), agendamiento_url, nombre_cda)


@router.post("/rtm-reminders/{reminder_id}/send-now", response_model=RTMReminderManualSendResponse)
def send_rtm_reminder_now(
    reminder_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    reminder = (
        db.query(RTMRenewalReminder)
        .filter(RTMRenewalReminder.id == reminder_id, RTMRenewalReminder.tenant_id == current_user.tenant_id)
        .first()
    )
    if not reminder:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recordatorio no encontrado")
    if not reminder.cliente_email and not reminder.cliente_celular:
        return RTMReminderManualSendResponse(sent=False, message="El cliente no tiene correo ni celular registrado.")

    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    nombre_cda = (
        tenant.nombre_comercial
        if tenant and tenant.nombre_comercial
        else (tenant.nombre if tenant else "CDASOFT")
    )
    tenant_slug = tenant.slug if tenant and tenant.slug else None
    agendamiento_url = (
        f"{settings.FRONTEND_URL.rstrip('/')}/agendar/{tenant_slug}"
        if tenant_slug
        else None
    )

    if (reminder.tipo_vehiculo or "").strip().lower() == "preventiva":
        html = generar_email_recordatorio_control_preventivo(
            nombre_cda=nombre_cda,
            nombre_cliente=reminder.cliente_nombre,
            placa=reminder.placa,
            tipo_servicio=_humanize_service(reminder.tipo_vehiculo),
            fecha_sugerida=_format_fecha_es(reminder.next_due_at),
            agendamiento_url=agendamiento_url,
        )
        subject = f"{nombre_cda} - Recordatorio de control preventivo"
    else:
        html = generar_email_recordatorio_proxima_rtm(
            nombre_cda=nombre_cda,
            nombre_cliente=reminder.cliente_nombre,
            placa=reminder.placa,
            tipo_servicio=_humanize_service(reminder.tipo_vehiculo),
            fecha_sugerida=_format_fecha_es(reminder.next_due_at),
            agendamiento_url=agendamiento_url,
        )
        subject = f"{nombre_cda} - Recordatorio de próxima RTM"
    email_sent = False
    if reminder.cliente_email:
        email_sent = bool(enviar_email(reminder.cliente_email, subject, html))
    wa_sent = False
    try:
        wa_kwargs = dict(
            db=db,
            tenant_id=reminder.tenant_id,
            celular=reminder.cliente_celular,
            nombre_cliente=reminder.cliente_nombre or "Cliente",
            nombre_cda=nombre_cda,
            placa=reminder.placa or "",
            fecha_sugerida=_format_fecha_es(reminder.next_due_at),
            agendar_url=enlace_agendar_publico(tenant_slug),
        )
        if (reminder.tipo_vehiculo or "").strip().lower() == "preventiva":
            wa_sent = bool(enviar_aviso_preventiva(**wa_kwargs))
        else:
            wa_sent = bool(enviar_aviso_rtm(**wa_kwargs))
    except Exception as exc:
        print(f"[WARN] No se pudo enviar WhatsApp de recordatorio: {exc}")
    sent = email_sent or wa_sent
    now = _now_naive()
    reminder.updated_at = now
    if sent:
        reminder.last_manual_sent_at = now
        reminder.last_management_at = now
        reminder.last_management_channel = "whatsapp_manual" if wa_sent and not email_sent else "email_manual"
        reminder.management_count = int(reminder.management_count or 0) + 1
        if (reminder.commercial_status or "pendiente") == "pendiente":
            reminder.commercial_status = "contactado"
        reminder.send_error = None
    else:
        reminder.send_error = "No fue posible enviar email ni WhatsApp"
    db.commit()
    return RTMReminderManualSendResponse(
        sent=bool(sent),
        message="Recordatorio enviado correctamente." if sent else "No fue posible enviar el recordatorio.",
    )


@router.post("/rtm-reminders/process")
def process_pending_rtm_reminders(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_acceso_calidad),
):
    processed = process_due_rtm_renewal_reminders(db, tenant_id=current_user.tenant_id, limit=200)
    return {"processed": processed}


@router.post("/rtm-reminders/{reminder_id}/touch-management", response_model=RTMReminderItem)
def touch_rtm_management(
    reminder_id: str,
    payload: RTMReminderTouchManagementRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_calidad_o_agendamiento),
):
    reminder = (
        db.query(RTMRenewalReminder)
        .filter(RTMRenewalReminder.id == reminder_id, RTMRenewalReminder.tenant_id == current_user.tenant_id)
        .first()
    )
    if not reminder:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recordatorio no encontrado")

    now = _now_naive()
    reminder.last_management_at = now
    reminder.last_management_channel = (payload.channel or "").strip().lower()
    reminder.management_count = int(reminder.management_count or 0) + 1
    if payload.auto_status:
        next_status = payload.auto_status.strip().lower()
        if next_status in {"contactado", "interesado", "agendado", "no responde", "descartado", "pendiente"}:
            reminder.commercial_status = next_status
    elif (reminder.commercial_status or "pendiente") == "pendiente":
        reminder.commercial_status = "contactado"
    reminder.updated_at = now
    db.commit()
    db.refresh(reminder)

    tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    nombre_cda = (
        tenant.nombre_comercial
        if tenant and tenant.nombre_comercial
        else (tenant.nombre if tenant else "CDASOFT")
    )
    agendamiento_url = (
        f"{settings.FRONTEND_URL.rstrip('/')}/agendar/{tenant.slug}"
        if tenant and tenant.slug
        else None
    )
    return _to_rtm_item(reminder, now, agendamiento_url, nombre_cda)

