"""
Utilidad para envío de emails
"""
import base64
import html
import re
import smtplib
from email import encoders
from email.mime.application import MIMEApplication
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.core.config import settings
from app.utils.nombres import formatear_nombre_comercial, formatear_nombre_persona

import httpx


def _ascii_attachment_filename(nombre: str) -> str:
    """Nombre de archivo seguro para Content-Disposition (evita rechazos SMTP/clientes)."""
    raw = (nombre or "adjunto").strip()
    base = re.sub(r"[^\w.\-]+", "_", raw, flags=re.UNICODE)
    return (base or "adjunto")[:180]


def _usa_resend() -> bool:
    return bool((getattr(settings, "RESEND_API_KEY", None) or "").strip())


def _email_from_header() -> str:
    addr = (getattr(settings, "EMAIL_FROM", None) or settings.SMTP_USER or "").strip()
    name = (getattr(settings, "EMAIL_FROM_NAME", None) or "CDASOFT").strip()
    if not addr:
        return name or "CDASOFT"
    if name:
        return f"{name} <{addr}>"
    return addr


def _enviar_via_resend(
    destinatario: str,
    asunto: str,
    cuerpo_html: str,
    adjuntos: list[tuple[str, bytes, str]] | None = None,
) -> bool:
    api_key = (settings.RESEND_API_KEY or "").strip()
    payload: dict = {
        "from": _email_from_header(),
        "to": [destinatario],
        "subject": asunto,
        "html": cuerpo_html,
    }
    if adjuntos:
        files = []
        for nombre, contenido, _mime in adjuntos:
            if not contenido:
                continue
            files.append(
                {
                    "filename": _ascii_attachment_filename(nombre),
                    "content": base64.b64encode(contenido).decode("ascii"),
                }
            )
        if files:
            payload["attachments"] = files
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        if resp.status_code >= 400:
            print(f"Error Resend ({resp.status_code}): {resp.text[:500]}")
            return False
        return True
    except Exception as e:
        print(f"Error al enviar email (Resend): {e}")
        return False


def enviar_email(destinatario: str, asunto: str, cuerpo_html: str) -> bool:
    """
    Enviar email. Producción: Resend si hay RESEND_API_KEY; si no, SMTP (p. ej. Gmail local).
    """
    if _usa_resend():
        return _enviar_via_resend(destinatario, asunto, cuerpo_html)
    try:
        mensaje = MIMEMultipart("alternative")
        mensaje["From"] = settings.SMTP_USER
        mensaje["To"] = destinatario
        mensaje["Subject"] = asunto

        parte_html = MIMEText(cuerpo_html, "html", "utf-8")
        mensaje.attach(parte_html)

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(mensaje)

        return True

    except Exception as e:
        print(f"Error al enviar email: {e}")
        return False


def enviar_email_con_adjuntos(
    destinatario: str,
    asunto: str,
    cuerpo_html: str,
    adjuntos: list[tuple[str, bytes, str]],
) -> bool:
    """
    Enviar email HTML con archivos adjuntos.
    Cada adjunto: (nombre_archivo, contenido_bytes, mime_type).
    """
    if _usa_resend():
        return _enviar_via_resend(destinatario, asunto, cuerpo_html, adjuntos=adjuntos)
    try:
        mensaje = MIMEMultipart("mixed")
        mensaje["From"] = settings.SMTP_USER
        mensaje["To"] = destinatario
        mensaje["Subject"] = asunto

        # alternative: texto plano + HTML mejora compatibilidad con clientes y adjuntos
        cuerpo = MIMEMultipart("alternative")
        texto_plano = (
            "Este mensaje requiere un cliente de correo con soporte HTML. "
            "Si no ve el contenido formateado, contacte al CDA."
        )
        cuerpo.attach(MIMEText(texto_plano, "plain", "utf-8"))
        cuerpo.attach(MIMEText(cuerpo_html, "html", "utf-8"))
        mensaje.attach(cuerpo)

        for nombre, contenido, mime_type in adjuntos:
            if not contenido:
                continue
            fname = _ascii_attachment_filename(nombre)
            if mime_type == "application/pdf":
                part = MIMEApplication(contenido, _subtype="pdf")
                part.add_header("Content-Disposition", "attachment", filename=fname)
                mensaje.attach(part)
            else:
                main_type, sub_type = (mime_type.split("/", 1) + ["octet-stream"])[:2]
                part = MIMEBase(main_type, sub_type)
                part.set_payload(contenido)
                encoders.encode_base64(part)
                part.add_header("Content-Disposition", "attachment", filename=fname)
                mensaje.attach(part)

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(mensaje)

        return True
    except Exception as e:
        print(f"Error al enviar email con adjuntos: {e}")
        return False


def _render_email_corporativo(title: str, body_html: str, label: str = "CDASOFT") -> str:
    """Plantilla corporativa base para estandarizar estilo de correos."""
    fuente = "Segoe UI, Arial, Helvetica, sans-serif"
    title_esc = html.escape(title or "")
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {{
                font-family: {fuente};
                line-height: 1.6;
                color: #0f172a;
                margin: 0;
                padding: 0;
                background: #eef2f7;
            }}
            .container {{
                max-width: 640px;
                margin: 0 auto;
                padding: 24px 16px;
            }}
            .brand-head {{
                background: linear-gradient(135deg, #0f172a, #1e3a8a);
                color: #e2e8f0;
                border-radius: 12px 12px 0 0;
                padding: 14px 20px;
                font-size: 12px;
                letter-spacing: 0.4px;
                text-transform: uppercase;
                font-weight: 600;
            }}
            .card {{
                background: #ffffff;
                border-radius: 0 0 12px 12px;
                padding: 28px 24px;
                border: 1px solid #dbe5f1;
                border-top: 0;
                box-shadow: 0 10px 24px rgba(15, 23, 42, 0.08);
            }}
            .title {{
                font-size: 28px;
                font-weight: 700;
                color: #0f172a;
                margin: 0 0 14px 0;
            }}
            .muted {{
                color: #475569;
                font-size: 14px;
            }}
            .highlight {{
                background: #f8fafc;
                border: 1px solid #e2e8f0;
                border-left: 4px solid #2563eb;
                border-radius: 8px;
                padding: 12px 14px;
                margin: 18px 0;
                color: #1e293b;
            }}
            .button {{
                display: inline-block;
                padding: 12px 20px;
                background-color: #0f172a;
                color: white !important;
                text-decoration: none;
                border-radius: 8px;
                margin: 14px 0;
                font-weight: 600;
            }}
            .legal {{
                margin-top: 20px;
                font-size: 11px;
                color: #94a3b8;
                border-top: 1px solid #e2e8f0;
                padding-top: 12px;
            }}
            p {{
                font-family: {fuente};
                font-size: 16px;
                line-height: 1.6;
                color: #0f172a;
            }}
        </style>
    </head>
    <body style="margin:0;padding:0;background:#eef2f7;font-family:{fuente};line-height:1.6;color:#0f172a;">
        <div class="container" style="max-width:640px;margin:0 auto;padding:24px 16px;font-family:{fuente};">
            <div class="brand-head" style="background-color:#0f172a;background-image:linear-gradient(135deg,#0f172a,#1e3a8a);color:#e2e8f0;border-radius:12px 12px 0 0;padding:14px 20px;font-size:12px;letter-spacing:0.4px;text-transform:uppercase;font-weight:600;font-family:{fuente};">{label}</div>
            <div class="card" style="background:#ffffff;border-radius:0 0 12px 12px;padding:28px 24px;border:1px solid #dbe5f1;border-top:0;font-family:{fuente};color:#0f172a;">
                <h1 class="title" style="font-family:{fuente};font-size:28px;font-weight:700;color:#0f172a;margin:0 0 14px 0;line-height:1.25;">{title_esc}</h1>
                {body_html}
                <p class="legal" style="margin-top:20px;font-size:11px;color:#94a3b8;border-top:1px solid #e2e8f0;padding-top:12px;font-family:{fuente};">
                    Este mensaje fue generado automáticamente por el sistema.
                </p>
            </div>
        </div>
    </body>
    </html>
    """


def _display_cliente(nombre_cliente: str | None) -> str:
    return formatear_nombre_persona(nombre_cliente, "Cliente")


def _display_cda(nombre_cda: str | None) -> str:
    return formatear_nombre_comercial(nombre_cda, "CDASOFT")


def _email_cta_button(href: str, text: str) -> str:
    """Botón CTA en HTML para correos (tabla + estilos inline; mejor soporte en clientes de correo)."""
    href_esc = html.escape(href, quote=True)
    text_esc = html.escape(text)
    # Mismo degradado que .brand-head; bgcolor fallback para clientes sin gradiente.
    btn_td = (
        '<td align="center" bgcolor="#0f172a" '
        'style="border-radius:8px;background-color:#0f172a;'
        'background-image:linear-gradient(135deg,#0f172a,#1e3a8a);">'
        f'<a href="{href_esc}" target="_blank" rel="noopener noreferrer" '
        'style="display:inline-block;padding:14px 26px;font-family:Segoe UI,Arial,sans-serif;'
        'font-size:15px;font-weight:600;color:#ffffff !important;text-decoration:none;'
        'line-height:1.25;mso-line-height-rule:exactly;">'
        f"{text_esc}</a></td>"
    )
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
        'style="width:100%;border-collapse:collapse;margin:0;">'
        '<tr><td align="center" style="padding:14px 0 0 0;">'
        '<table role="presentation" cellspacing="0" cellpadding="0" border="0" '
        'style="border-collapse:separate;mso-table-lspace:0pt;mso-table-rspace:0pt;">'
        f"<tr>{btn_td}</tr></table></td></tr></table>"
    )


def generar_email_copia_cda_documento_soporte(
    nombre_organizacion: str,
    nombre_proveedor: str,
    concepto_egreso: str,
    monto_egreso_texto: str,
    numero_documento: str,
    reference_code: str,
    public_url: str | None,
) -> str:
    """HTML de copia interna (CDA) cuando Factus emite un documento soporte electrónico."""
    safe_org = html.escape((nombre_organizacion or "").strip() or "CDA")
    safe_prov = html.escape((nombre_proveedor or "").strip() or "—")
    raw_concepto = (concepto_egreso or "").strip()
    if len(raw_concepto) > 140:
        raw_concepto = raw_concepto[:137].rstrip() + "…"
    safe_concepto = html.escape(raw_concepto) if raw_concepto else "—"
    safe_monto = html.escape((monto_egreso_texto or "").strip() or "—")
    safe_num = html.escape((numero_documento or "").strip() or "—")
    safe_ref = html.escape((reference_code or "").strip())
    url = (public_url or "").strip()

    if url:
        cta = _email_cta_button(url, "Abrir documento en el visor DIAN / Factus")
        link_fallback = f"""
    <p class="muted">Si el botón no funciona, copie y pegue este enlace:</p>
    <p class="muted" style="word-break:break-all;">{html.escape(url)}</p>
    """
    else:
        cta = ""
        link_fallback = (
            '<p class="muted">No hay enlace público disponible en esta notificación; '
            "consulte el documento en Factus o en los reportes del sistema.</p>"
        )

    body_html = f"""
    <p>Se emitió y validó un <strong>documento soporte electrónico</strong> a favor del proveedor indicado.</p>
    <div class="highlight">
        <strong>Organización:</strong> {safe_org}<br/>
        <strong>Proveedor:</strong> {safe_prov}<br/>
        <strong>Concepto:</strong> {safe_concepto}<br/>
        <strong>Valor del egreso:</strong> {safe_monto}<br/>
        <strong>Número:</strong> {safe_num}<br/>
        <strong>Referencia interna:</strong> {safe_ref}
    </div>
    {cta}
    {link_fallback}
    <p class="muted" style="font-size:13px;margin-top:18px;">
        Este mensaje se envía porque configuró un correo de notificación en Factus (documento soporte).
    </p>
    """
    return _render_email_corporativo(
        title=f"Documento soporte emitido — {safe_org}",
        body_html=body_html,
        label=f"Factus / DIAN — {safe_org}",
    )


def generar_email_recuperacion_password(
    nombre: str,
    enlace_reset: str,
    tenant_nombre: str | None = None,
) -> str:
    """
    Generar HTML del email de recuperación de contraseña
    
    Args:
        nombre: Nombre del usuario
        enlace_reset: URL con el token para resetear contraseña
    
    Returns:
        HTML del email
    """
    tenant_display = (tenant_nombre or "").strip()
    body_html = f"""
    <p>Hola {nombre},</p>
    <p>Recibimos una solicitud para restablecer la contraseña de tu cuenta.</p>
    {f'<p class="muted"><strong>Tenant:</strong> {tenant_display}</p>' if tenant_display else ''}
    <p>Haz clic en el siguiente botón para crear una nueva contraseña:</p>
    <p style="text-align:center;">
        <a href="{enlace_reset}" class="button">Restablecer contraseña</a>
    </p>
    <div class="highlight">
        <strong>Importante:</strong>
        <ul style="margin:8px 0 0 18px; padding:0;">
            <li>Este enlace es válido por <strong>30 minutos</strong>.</li>
            <li>Si no solicitaste este cambio, ignora este mensaje.</li>
            <li>Tu contraseña actual seguirá vigente.</li>
        </ul>
    </div>
    <p class="muted">Si el botón no funciona, copia y pega este enlace:</p>
    <p class="muted" style="word-break: break-all;">{enlace_reset}</p>
    """
    return _render_email_corporativo(
        title=f"Recuperación de contraseña{' - ' + tenant_display if tenant_display else ''}",
        body_html=body_html,
        label=f"Seguridad {tenant_display}" if tenant_display else "Seguridad CDASOFT",
    )


def generar_email_codigo_onboarding(nombre_cda: str, codigo: str) -> str:
    """Generar HTML para código de verificación de onboarding."""
    body_html = f"""
    <p>Recibimos una solicitud para crear el CDA <strong>{nombre_cda}</strong>.</p>
    <p>Usa este código para continuar el registro:</p>
    <div class="highlight" style="text-align:center;">
        <span style="font-size:32px; letter-spacing:6px; font-weight:700;">{codigo}</span>
    </div>
    <p class="muted">El código expira en 15 minutos y solo puede usarse una vez.</p>
    """
    return _render_email_corporativo(
        title=f"Código de verificación - {nombre_cda}",
        body_html=body_html,
        label=f"Onboarding - {nombre_cda}",
    )


def generar_email_bienvenida_tenant(nombre_cda: str, nombre_admin: str, login_url: str) -> str:
    """Email de bienvenida con URL personalizada del tenant."""
    body_html = f"""
    <p>Hola {nombre_admin},</p>
    <p>Tu CDA <strong>{nombre_cda}</strong> ya está creado.</p>
    <p>Tu URL personalizada para ingresar es:</p>
    <div class="highlight">
        <strong>{login_url}</strong>
    </div>
    <p style="text-align:center;">
        <a href="{login_url}" class="button">Ingresar a mi CDA</a>
    </p>
    <p class="muted">Guarda este enlace y compártelo solo con tu equipo autorizado.</p>
    """
    return _render_email_corporativo(
        title=f"Bienvenido a {nombre_cda}",
        body_html=body_html,
        label=f"Alta de tenant - {nombre_cda}",
    )


def generar_email_bienvenida_recepcion_cliente(
    nombre_cda: str,
    placa_vehiculo: str,
    *,
    correo_contacto_cda: str | None = None,
) -> str:
    """Email de bienvenida para cliente al registrar su vehículo en recepción (incluye aviso Ley 1581)."""
    safe_cda = html.escape(_display_cda(nombre_cda))
    safe_placa = html.escape(placa_vehiculo or "")
    contacto = (correo_contacto_cda or "").strip()
    if contacto:
        contacto_html = (
            "Para ejercer sus derechos de <strong>acceso, rectificación, actualización, supresión y revocación</strong> "
            "(según corresponda y según lo indicado en dicha política), puede escribirnos a "
            f'<a href="mailto:{html.escape(contacto)}">{html.escape(contacto)}</a>.'
        )
    else:
        contacto_html = (
            "Para ejercer sus derechos de <strong>acceso, rectificación, actualización, supresión y revocación</strong> "
            "(según corresponda y según lo indicado en dicha política), puede contactarnos en nuestro "
            "punto de atención o solicitar el canal habilitado por el CDA."
        )

    sarlaft_disclaimer_html = """
        <p style="font-size:14px; line-height:1.6; color:#334155; margin:0 0 12px 0;">
            En el marco de nuestras obligaciones de cumplimiento <strong>SARLAFT</strong>, la información podrá ser
            utilizada para validaciones en listas vinculantes/restrictivas y análisis de señales de alerta.
        </p>
        <p style="font-size:14px; line-height:1.6; color:#334155; margin:0;">
            Cuando exista obligación legal o requerimiento de autoridad competente, la información podrá ser
            reportada o suministrada a la <strong>UIAF</strong> y demás autoridades, a través de los canales oficiales.
        </p>
    """

    habeas_html = f"""
    <div style="margin-top:22px; padding-top:18px; border-top:1px solid #e2e8f0;">
        <p style="font-size:14px; line-height:1.6; color:#334155; margin:0 0 12px 0;">
            Al hacer uso de nuestros servicios y registrar su vehículo en <strong>{safe_cda}</strong>, usted acepta de manera
            <strong>expresa, informada y previa</strong> el tratamiento de sus datos personales conforme a la
            <strong>Ley 1581 de 2012</strong> y demás normas aplicables.
        </p>
        {sarlaft_disclaimer_html}
        <p style="font-size:14px; line-height:1.6; color:#334155; margin:0 0 12px 0;">
            Adjunto encontrará la <strong>política de tratamiento de datos personales</strong> (documento PDF).
        </p>
        <p style="font-size:14px; line-height:1.6; color:#334155; margin:0;">
            {contacto_html}
        </p>
    </div>
    """

    body_html = f"""
    <p class="muted">
        Queremos que sepas que estamos muy felices de que cuentes con nosotros y nos sentimos
        más que satisfechos de que deposites tu confianza en nuestro trabajo.
        Para nosotros es un placer atenderte.
    </p>
    <div class="highlight">
        Tu vehículo de placa <strong>{safe_placa}</strong> ya se encuentra en revisión.
        Mientras tanto, te invitamos a pasar a nuestra sala de espera, donde puedes relajarte
        y disfrutar de las amenidades que {safe_cda} tiene preparadas para ti.
    </div>
    <p>Estamos para servirte.</p>
    <p class="muted">
        Saludos,<br />
        El equipo de {safe_cda}
    </p>
    {habeas_html}
    """
    return _render_email_corporativo(
        title=f"¡Bienvenido a {html.escape(nombre_cda or '')}!",
        body_html=body_html,
        label=f"Notificación de recepción - {html.escape(nombre_cda or '')}",
    )


def generar_email_peritaje_informe(
    nombre_cda: str,
    placa_vehiculo: str,
) -> str:
    """Agradecimiento al cerrar el peritaje. El CDA ya entregó y explicó el informe."""
    safe_cda = html.escape(_display_cda(nombre_cda))
    safe_placa = html.escape((placa_vehiculo or "").strip().upper())
    body_html = f"""
    <p>Te informamos que el peritaje de tu vehículo (placa <strong>{safe_placa}</strong>) ha finalizado satisfactoriamente en <strong>{safe_cda}</strong>.</p>
    <div class="highlight">
        Nuestro equipo ya debió entregarte el informe de resultados y explicarte los hallazgos de la inspección;
        de lo contrario, uno de nuestros asesores se comunicará contigo en breve para hacerlo.
        Si algo no quedó claro, puedes volver al punto de atención y te lo contamos de nuevo.
    </div>
    <p><strong>¡Gracias por confiar en {safe_cda}!</strong></p>
    <p>Trabajamos por tu tranquilidad y confianza al elegir tu próximo vehículo.</p>
    <p class="muted">
        Saludos,<br />
        {safe_cda}
    </p>
    """
    return _render_email_corporativo(
        title=f"Gracias por tu peritaje en {safe_cda}",
        body_html=body_html,
        label=f"Peritaje - {safe_cda}",
    )


def generar_email_llamado_caja_cliente(
    nombre_cda: str,
    nombre_cliente: str,
) -> str:
    """Email para invitar al cliente a pasar a caja antes de finalizar revisión."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    body_html = f"""
    <p>Estimado/a <strong>{nombre_cliente}</strong>,</p>
    <div class="highlight">
        Te invitamos a pasar a nuestra caja <strong>{nombre_cda}</strong> para realizar el pago correspondiente.
        De esta manera, cuando tu vehículo esté completamente listo, podremos agilizar tu salida.
    </div>
    <p>Agradecemos tu confianza y quedamos atentos.</p>
    <p class="muted">
        Saludos cordiales,<br />
        Equipo {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title="Notificación de pago en caja",
        body_html=body_html,
        label=f"Caja - {nombre_cda}",
    )


def generar_email_recibo_pago_cliente(
    nombre_cda: str,
    nombre_cliente: str,
    placa_vehiculo: str,
    *,
    factura_url: str | None = None,
    factura_numero: str | None = None,
    factura_pdf_adjunto: bool = False,
) -> str:
    """Email para enviar recibo de pago al cliente luego del cobro en caja. Opcionalmente factura DIAN/Factus."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    recibo_txt = "Adjunto encontrarás el recibo de tu pago"
    if factura_pdf_adjunto:
        recibo_txt = "Adjunto encontrarás el recibo de tu pago y la factura electrónica de venta (DIAN)"
    elif factura_url:
        recibo_txt = "Adjunto encontrarás el recibo de tu pago; también incluimos el enlace a tu factura electrónica"

    fac_block = ""
    if factura_url or factura_numero:
        num = (factura_numero or "").strip()
        fac_block = "<p>"
        if num:
            fac_block += f"<strong>Factura electrónica (DIAN):</strong> {html.escape(num)}<br />"
        if factura_url:
            fac_block += _email_cta_button(
                factura_url, "Ver o descargar factura electrónica"
            )
        fac_block += "</p>"

    body_html = f"""
    <p>Estimado/a <strong>{nombre_cliente}</strong>,</p>
    <div class="highlight">
        {recibo_txt} del vehículo de placa <strong>{placa_vehiculo}</strong>.
        Queremos agradecerte por haber depositado tu confianza en <strong>{nombre_cda}</strong>;
        para nosotros es un gusto atender a clientes como tú.
    </div>
    {fac_block}
    <p>
        Esperamos que tu experiencia haya sido satisfactoria y te invitamos a regresar cuando lo necesites.
        Estaremos encantados de seguir siendo tu centro de diagnóstico de confianza.
    </p>
    <p><strong>Con {nombre_cda}, siempre estás seguro.</strong></p>
    <p class="muted">
        Saludos cordiales,<br />
        Equipo {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title="Recibo de pago",
        body_html=body_html,
        label=f"Caja - {nombre_cda}",
    )


def generar_email_recibo_pago_saas(
    nombre_cda: str,
    referencia: str,
    monto: float,
    fecha_pago: str,
    proximo_cobro: str,
) -> str:
    nombre_cda = _display_cda(nombre_cda)
    body_html = f"""
    <p>Hemos registrado tu pago para <strong>{nombre_cda}</strong>.</p>
    <div class="highlight">
        <p style="margin:0 0 6px 0;"><strong>Referencia:</strong> {referencia}</p>
        <p style="margin:0 0 6px 0;"><strong>Monto:</strong> ${monto:,.0f}</p>
        <p style="margin:0 0 6px 0;"><strong>Fecha de pago:</strong> {fecha_pago}</p>
        <p style="margin:0;"><strong>Próximo cobro:</strong> {proximo_cobro}</p>
    </div>
    <p class="muted">Adjunto encontrarás el recibo en PDF.</p>
    """
    return _render_email_corporativo(
        title=f"Recibo de pago - {nombre_cda}",
        body_html=body_html,
        label=f"Facturación - {nombre_cda}",
    )


def generar_email_licencia_cdasoft(
    *,
    nombre_saludo: str,
    nombre_cda: str,
    plan: str,
    vigencia: str,
    sedes: str,
    valor: str,
    es_primera: bool,
    incluye_recibo: bool,
) -> str:
    """Correo al activar o renovar una licencia paga. El contrato va en el PDF adjunto."""
    saludo = html.escape(nombre_saludo or "")
    cda = html.escape(_display_cda(nombre_cda))
    plan_s = html.escape(plan)
    vigencia_s = html.escape(vigencia)
    sedes_s = html.escape(sedes)
    valor_s = html.escape(valor)
    if es_primera:
        apertura = (
            f"¡Qué gusto saludarte! Te damos la bienvenida a CDASOFT y te confirmamos que "
            f"la licencia de <strong>{cda}</strong> ya se encuentra activa y lista para operar."
        )
    else:
        apertura = (
            f"Te confirmamos que la licencia de <strong>{cda}</strong> fue renovada y sigue activa."
        )
    if incluye_recibo:
        adjunto = (
            "Adjuntos a este mensaje van el Contrato de Licenciamiento, Confidencialidad (NDA) y "
            "Encargo de Tratamiento de Datos Personales de este periodo y el recibo de pago. "
            "Al realizar el pago y activar la licencia, el CDA acepta los términos de dicho contrato."
        )
    else:
        adjunto = (
            "Adjunto a este mensaje encontrarás el Contrato de Licenciamiento, Confidencialidad (NDA) y "
            "Encargo de Tratamiento de Datos Personales correspondiente a este periodo, con el cual "
            "respaldamos la privacidad y exclusividad de la información de tu CDA y de tus clientes. "
            "Al realizar el pago y activar la licencia, el CDA acepta los términos de dicho contrato. "
            "Tu factura electrónica se enviará por separado a través de los canales correspondientes."
        )
    hola = f"Hola {saludo}," if saludo else "Hola,"
    body_html = f"""
    <p>{hola}</p>
    <p>{apertura}</p>
    <p>A continuación, te compartimos el resumen ejecutivo de tu plan para este periodo:</p>
    <div class="highlight">
        <p style="margin:0 0 6px 0;"><strong>Plan:</strong> {plan_s}</p>
        <p style="margin:0 0 6px 0;"><strong>Vigencia:</strong> {vigencia_s}</p>
        <p style="margin:0 0 6px 0;"><strong>Sedes habilitadas:</strong> {sedes_s}</p>
        <p style="margin:0;"><strong>Valor del periodo:</strong> {valor_s}</p>
    </div>
    <p>{adjunto}</p>
    <p>
        Te recomendamos conservar este correo y el documento PDF adjunto como soporte administrativo
        y de cumplimiento. Si necesitas apoyo o acompañamiento en tu operación, escríbenos directamente
        a <a href="mailto:gerencia@prometheustech.com.co">gerencia@prometheustech.com.co</a>;
        será un gusto atenderte.
    </p>
    <p>Un saludo cordial,</p>
    <p><strong>PROMETHEUS TECH S.A.S.</strong><br/>CDASOFT</p>
    """
    return _render_email_corporativo(
        title=f"Licencia {plan_s} - {cda}",
        body_html=body_html,
        label="Licencia CDASOFT",
    )


def generar_email_encuesta_calidad_cliente(
    nombre_cda: str,
    nombre_cliente: str,
    survey_link: str,
) -> str:
    """Email de invitación a encuesta de calidad post-servicio."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    body_html = f"""
    <p>Estimado/a <strong>{nombre_cliente}</strong>,</p>
    <p>
        Agradecemos nuevamente que hayas confiado en nosotros para el cuidado de tu vehículo.
        Para nosotros es muy importante conocer tu opinión, ya que nos ayuda a seguir mejorando.
    </p>
    <p>
        Te invitamos a responder una breve encuesta sobre tu experiencia.
        Solo toma un minuto y tus comentarios son muy valiosos para nosotros.
    </p>
    <p style="text-align:center;">
        <a href="{survey_link}" class="button">Responder encuesta</a>
    </p>
    <p class="muted" style="word-break: break-all;">
        Si el botón no funciona, copia y pega este enlace:<br />
        {survey_link}
    </p>
    <p>
        Agradecemos de antemano tu tiempo y esperamos verte pronto.
    </p>
    <p class="muted">
        Saludos cordiales,<br />
        Equipo {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title=f"Tu experiencia en {nombre_cda}",
        body_html=body_html,
        label=f"Calidad - {nombre_cda}",
    )


def generar_email_confirmacion_cita(
    nombre_cda: str,
    nombre_cliente: str,
    fecha_legible: str,
    hora_legible: str,
    placa: str,
    tipo_servicio: str,
    valor_aproximado: str | None = None,
    google_calendar_url: str | None = None,
    ics_download_url: str | None = None,
    sede_nombre: str | None = None,
) -> str:
    """Email de confirmación de agendamiento."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    sede_html = (
        f'<p style="margin:0 0 6px 0;">🏢 <strong>Sede:</strong> {html.escape(sede_nombre)}</p>'
        if sede_nombre
        else ""
    )
    body_html = f"""
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>¡Qué bien que ya tienes tu cita con nosotros! Queremos dejarte toda la información para que llegues sin preocupaciones:</p>
    <div class="highlight">
        <p style="margin:0 0 6px 0;">📌 <strong>Día:</strong> {fecha_legible}</p>
        <p style="margin:0 0 6px 0;">⏰ <strong>Hora:</strong> {hora_legible}</p>
        {sede_html}
        <p style="margin:0 0 6px 0;">📍 <strong>Placa:</strong> {placa}</p>
        <p style="margin:0 0 6px 0;">🔧 <strong>Servicio:</strong> {tipo_servicio}</p>
        {f'<p style="margin:0;">💰 <strong>Valor aprox.:</strong> {valor_aproximado}</p>' if valor_aproximado else ''}
    </div>
    <p>
        Te invitamos a llegar unos minutos antes para registrarte y pasar tranquilamente a nuestra sala de espera,
        donde podrás relajarte mientras cuidamos de tu vehículo.
    </p>
    <p><strong>¡Te esperamos!</strong></p>
    {(
        f'''
        <p style="text-align:center;">
            <a href="{google_calendar_url}" class="button">Agregar a Google Calendar</a>
        </p>
        '''
        if google_calendar_url
        else ''
    )}
    {(
        f'''
        <p class="muted" style="text-align:center; margin-top:8px;">
            También puedes descargar el evento en formato calendario:
            <a href="{ics_download_url}" style="color:#2563eb; text-decoration:none; font-weight:600;">Descargar .ics</a>
        </p>
        '''
        if ics_download_url
        else ''
    )}
    <p class="muted">
        Saludos,<br />
        El equipo de {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title=f"Confirmación de cita - {nombre_cda}",
        body_html=body_html,
        label=f"Agendamiento - {nombre_cda}",
    )


def generar_email_recordatorio_cita(
    nombre_cda: str,
    nombre_cliente: str,
    fecha_legible: str,
    hora_legible: str,
    placa: str,
    tipo_servicio: str,
    google_calendar_url: str | None = None,
    ics_download_url: str | None = None,
    sede_nombre: str | None = None,
) -> str:
    """Email de recordatorio de cita próxima."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    sede_html = (
        f'<p style="margin:0 0 6px 0;">🏢 <strong>Sede:</strong> {html.escape(sede_nombre)}</p>'
        if sede_nombre
        else ""
    )
    body_html = f"""
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>Te recordamos que tu cita en <strong>{nombre_cda}</strong> está próxima:</p>
    <div class="highlight">
        <p style="margin:0 0 6px 0;">📌 <strong>Día:</strong> {fecha_legible}</p>
        <p style="margin:0 0 6px 0;">⏰ <strong>Hora:</strong> {hora_legible}</p>
        {sede_html}
        <p style="margin:0 0 6px 0;">📍 <strong>Placa:</strong> {placa}</p>
        <p style="margin:0;">🔧 <strong>Servicio:</strong> {tipo_servicio}</p>
    </div>
    <p>Te recomendamos llegar unos minutos antes para agilizar tu registro.</p>
    {(
        f'''
        <p style="text-align:center;">
            <a href="{google_calendar_url}" class="button">Agregar a Google Calendar</a>
        </p>
        '''
        if google_calendar_url
        else ''
    )}
    {(
        f'''
        <p class="muted" style="text-align:center; margin-top:8px;">
            También puedes descargar el evento en formato calendario:
            <a href="{ics_download_url}" style="color:#2563eb; text-decoration:none; font-weight:600;">Descargar .ics</a>
        </p>
        '''
        if ics_download_url
        else ''
    )}
    <p class="muted">
        Saludos,<br />
        El equipo de {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title=f"Recordatorio de cita - {nombre_cda}",
        body_html=body_html,
        label=f"Agendamiento - {nombre_cda}",
    )


def generar_email_recordatorio_proxima_rtm(
    nombre_cda: str,
    nombre_cliente: str,
    placa: str,
    tipo_servicio: str,
    fecha_sugerida: str,
    agendamiento_url: str | None = None,
    etapa: str = "proximo",
) -> str:
    """Recordatorio de próxima RTM (renovación anual). No mezcla preventiva."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    vencida = (etapa or "proximo").strip().lower() == "vencido"
    if vencida:
        intro_html = f"""
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>La revisión técnico-mecánica de tu vehículo ya venció y queremos ayudarte a ponerla al día.</p>
    <p>Te invitamos a volver a <strong>{nombre_cda}</strong> para realizar tu nueva revisión. Agendar es súper fácil:</p>
        """
        fecha_label = "Fecha de vencimiento"
        title = f"RTM vencida - {nombre_cda}"
        label = f"RTM vencida - {nombre_cda}"
        cierre = "Si ya la hiciste, puedes ignorar este mensaje. Si no, te esperamos para dejarla en regla."
    else:
        intro_html = f"""
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>¿Ya revisaste la vigencia de tu revisión técnico-mecánica? La que hiciste con nosotros se está por vencer, y queremos recordártelo a tiempo para que no te pille desprevenido.</p>
    <p>Te invitamos a volver a <strong>{nombre_cda}</strong> para realizar tu nueva revisión. Agendar es súper fácil:</p>
        """
        fecha_label = "Fecha sugerida"
        title = f"Recordatorio de próxima RTM - {nombre_cda}"
        label = f"Renovación RTM - {nombre_cda}"
        cierre = "Sigue disfrutando de nuestra sala de espera, atención rápida y todo el respaldo que ya conoces. ¡Nos encantaría volver a verte!"
    body_html = f"""
    {intro_html}
    <div class="highlight">
        <p style="margin:0 0 6px 0;">📍 <strong>Placa:</strong> {placa}</p>
        <p style="margin:0 0 6px 0;">🔧 <strong>Servicio:</strong> {tipo_servicio}</p>
        <p style="margin:0;"><strong>{fecha_label}:</strong> {fecha_sugerida}</p>
    </div>
    {(
        f'''
        <p style="text-align:center;">
            <a href="{agendamiento_url}" class="button">Agendar tu cita</a>
        </p>
        <p class="muted" style="text-align:center; margin-top:8px;">
            Si el botón no abre, copia este enlace:
            <span style="word-break:break-all;">{agendamiento_url}</span>
        </p>
        '''
        if agendamiento_url
        else ''
    )}
    <p>{cierre}</p>
    <p><strong>¡Que tengas un excelente día!</strong></p>
    <p class="muted">
        Saludos,<br />
        El equipo de {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title=title,
        body_html=body_html,
        label=label,
    )


def _motivo_campana_en_oracion(etiqueta: str | None) -> str:
    """Frase para tejer el motivo (no un tag crudo detrás de dos puntos)."""
    t = (etiqueta or "").strip() or "nuestra jornada de revisión"
    low = t.lower()
    if low.startswith(("la ", "el ", "las ", "los ", "esta ", "este ", "nuestra ", "nuestro ")):
        return t
    return f"la {t}"


def _bloque_cta_agendar(agendamiento_url: str) -> str:
    """Mismo botón de tabla/inline que el resto de correos CDASoft (Gmail respeta la fuente)."""
    href = html.escape(agendamiento_url)
    cta = _email_cta_button(agendamiento_url, "Agendar tu cita")
    return f"""
        {cta}
        <p class="muted" style="text-align:center;margin-top:8px;font-family:Segoe UI,Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">
            Si el botón no abre, copia este enlace:
            <span style="word-break:break-all;">{href}</span>
        </p>
    """


_MESES_ES = (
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
)
_ISO_FECHA = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def fecha_humana_es(texto: str | None) -> str:
    """Convierte YYYY-MM-DD a «21 de noviembre de 2026». Otro texto se deja igual."""
    crudo = (texto or "").strip()
    match = _ISO_FECHA.match(crudo)
    if not match:
        return crudo
    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    if month < 1 or month > 12 or day < 1 or day > 31:
        return crudo
    return f"{day} de {_MESES_ES[month - 1]} de {year}"


def fecha_desde_motivo_campana(motivo: str | None) -> str:
    """Quita el prefijo de motivo de audiencia y deja la fecha en español."""
    texto = (motivo or "").strip()
    for prefix in ("RTM vence el ", "Preventiva vence el ", "Última visita "):
        if texto.startswith(prefix):
            texto = texto[len(prefix) :].strip()
            break
    return fecha_humana_es(texto)


def servicio_campana(tipo: str | None) -> str:
    if (tipo or "").strip().lower() == "preventiva_por_vencer":
        return "Control preventivo"
    return "Revisión técnico-mecánica"


def cuerpo_texto_predeterminado(*, tipo: str, etiqueta: str | None = None) -> tuple[str, str]:
    """Asunto y cuerpo plano (editables). Placeholders: {{nombre}} {{cda}} {{placa}} {{fecha}}."""
    tipo_n = (tipo or "").strip().lower()
    if tipo_n == "por_vencer":
        return (
            "{{cda}} - Recordatorio de próxima RTM",
            "Hola {{nombre}},\n\n"
            "¿Ya revisó la vigencia de su revisión técnico-mecánica? La que hizo con nosotros "
            "se está por vencer, y queremos recordárselo a tiempo.\n\n"
            "Placa: {{placa}}\n"
            "Fecha sugerida: {{fecha}}\n\n"
            "Si ya la hizo, puede ignorar este mensaje.",
        )
    if tipo_n == "preventiva_por_vencer":
        return (
            "{{cda}} - Recordatorio de control preventivo",
            "Hola {{nombre}},\n\n"
            "Te escribimos de {{cda}} para recordarte el control preventivo de tu vehículo {{placa}}. "
            "¡Visítanos y mantén tu vehículo al día!\n\n"
            "Fecha sugerida: {{fecha}}\n\n"
            "¿Te gustaría agendar tu cita?",
        )
    if tipo_n == "inactivos":
        return (
            "{{cda}} - Lo esperamos para su revisión",
            "Hola {{nombre}},\n\n"
            "En {{cda}} hace tiempo no vemos la placa {{placa}} y queremos volver a atenderle. "
            "Una revisión técnico-mecánica a tiempo le evita contratiempos en carretera.\n\n"
            "Si ya nos visitó o tiene cita, puede ignorar este mensaje.",
        )
    motivo = _motivo_campana_en_oracion(etiqueta)
    return (
        f"{{{{cda}}}} — Adelante su revisión en {motivo}",
        "Hola {{nombre}},\n\n"
        f"Con motivo de {motivo}, en {{{{cda}}}} lo invitamos a adelantar su revisión "
        "técnico-mecánica. Hacerla ahora le evita filas y deja el vehículo listo para el camino.\n\n"
        "Si ya tiene cita o acaba de hacérsela, ignore este mensaje.",
    )


def _aplicar_placeholders_campana(
    texto: str,
    *,
    nombre_cda: str,
    nombre_cliente: str,
    placa: str | None,
    fecha: str | None,
) -> str:
    return (
        (texto or "")
        .replace("{{nombre}}", nombre_cliente)
        .replace("{{cda}}", nombre_cda)
        .replace("{{placa}}", (placa or "").strip() or "su vehículo")
        .replace("{{fecha}}", (fecha or "").strip() or "próximamente")
    )


def generar_email_desde_cuerpo_libre(
    *,
    nombre_cda: str,
    nombre_cliente: str,
    placa: str | None,
    agendamiento_url: str,
    asunto: str,
    cuerpo_texto: str,
    fecha: str | None = None,
    servicio: str | None = None,
) -> tuple[str, str]:
    """Carta corporativa a partir de un cuerpo plano escrito por el CDA o por el Asistente CDASoft."""
    cda = _display_cda(nombre_cda)
    persona = _display_cliente(nombre_cliente)
    placa_raw = (placa or "").strip()
    fecha_raw = fecha_desde_motivo_campana(fecha)
    servicio_txt = (servicio or "").strip() or "Revisión técnico-mecánica"
    asunto_f = _aplicar_placeholders_campana(
        (asunto or "").strip() or f"{cda} — Invitación a revisión",
        nombre_cda=cda,
        nombre_cliente=persona,
        placa=placa_raw,
        fecha=fecha_raw,
    )
    filled = _aplicar_placeholders_campana(
        (cuerpo_texto or "").strip(),
        nombre_cda=cda,
        nombre_cliente=persona,
        placa=placa_raw,
        fecha=fecha_raw,
    )
    if not filled:
        raise ValueError("El cuerpo del correo está vacío.")
    bloques = []
    p_style = (
        "font-family:Segoe UI,Arial,Helvetica,sans-serif;font-size:16px;"
        "line-height:1.6;color:#0f172a;margin:0 0 14px 0;"
    )
    for bloque in filled.split("\n\n"):
        limpio = html.escape(bloque.strip()).replace("\n", "<br />")
        if limpio:
            bloques.append(f'<p style="{p_style}">{limpio}</p>')
    highlight = ""
    if placa_raw:
        highlight = f"""
    <div class="highlight" style="background:#f8fafc;border:1px solid #e2e8f0;border-left:4px solid #1e3a8a;border-radius:8px;padding:12px 14px;margin:18px 0;color:#1e293b;font-family:Segoe UI,Arial,Helvetica,sans-serif;">
        <p style="margin:0 0 6px 0;font-family:Segoe UI,Arial,Helvetica,sans-serif;">📍 <strong>Placa:</strong> {html.escape(placa_raw)}</p>
        <p style="margin:0;font-family:Segoe UI,Arial,Helvetica,sans-serif;">🔧 <strong>Servicio:</strong> {html.escape(servicio_txt)}</p>
    </div>
        """
    cta = _bloque_cta_agendar(agendamiento_url) if agendamiento_url else ""
    intro_cta = (
        ""
        if "agendar" in filled.lower()
        else f'<p style="{p_style}">Agendar su cita es sencillo:</p>'
    )
    body_html = f"""
    {"".join(bloques)}
    {highlight}
    {intro_cta}
    {cta}
    <p class="muted" style="font-family:Segoe UI,Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">
        Saludos,<br />
        El equipo de {html.escape(cda)}
    </p>
    """
    return asunto_f[:180], _render_email_corporativo(
        title=asunto_f[:80],
        body_html=body_html,
        label=f"Campaña - {cda}",
    )


def generar_email_campana(
    *,
    nombre_cda: str,
    nombre_cliente: str,
    placa: str | None,
    agendamiento_url: str,
    tipo: str,
    etiqueta: str | None = None,
    motivo: str | None = None,
    asunto_libre: str | None = None,
    cuerpo_libre: str | None = None,
) -> tuple[str, str]:
    """Correo de campaña Comunicaciones. Misma cáscara corporativa que el cron de RTM."""
    if (cuerpo_libre or "").strip():
        fecha = fecha_desde_motivo_campana(motivo) or None
        return generar_email_desde_cuerpo_libre(
            nombre_cda=nombre_cda,
            nombre_cliente=nombre_cliente,
            placa=placa,
            agendamiento_url=agendamiento_url,
            asunto=asunto_libre or "",
            cuerpo_texto=cuerpo_libre or "",
            fecha=fecha,
            servicio=servicio_campana(tipo),
        )
    tipo_n = (tipo or "").strip().lower()
    if tipo_n == "por_vencer":
        fecha = html.escape(fecha_desde_motivo_campana(motivo) or "próximamente")
        html_cuerpo = generar_email_recordatorio_proxima_rtm(
            nombre_cda,
            nombre_cliente,
            (placa or "").strip() or "sin placa",
            "Revisión técnico-mecánica",
            fecha,
            agendamiento_url,
            etapa="proximo",
        )
        return f"{_display_cda(nombre_cda)} - Recordatorio de próxima RTM", html_cuerpo
    if tipo_n == "preventiva_por_vencer":
        fecha = html.escape(fecha_desde_motivo_campana(motivo) or "próximamente")
        html_cuerpo = generar_email_recordatorio_control_preventivo(
            nombre_cda,
            nombre_cliente,
            (placa or "").strip() or "sin placa",
            "Control preventivo",
            fecha,
            agendamiento_url,
            etapa="proximo",
        )
        return f"{_display_cda(nombre_cda)} - Recordatorio de control preventivo", html_cuerpo
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    placa_raw = (placa or "").strip()
    placa_txt = html.escape(placa_raw) if placa_raw else ""
    cta = _bloque_cta_agendar(agendamiento_url) if agendamiento_url else ""
    if tipo_n == "inactivos":
        highlight = ""
        if placa_txt:
            highlight = f"""
    <div class="highlight">
        <p style="margin:0 0 6px 0;">📍 <strong>Placa:</strong> {placa_txt}</p>
        <p style="margin:0;">🔧 <strong>Servicio:</strong> Revisión técnico-mecánica</p>
    </div>
            """
        title = f"Lo esperamos de nuevo - {nombre_cda}"
        label = f"Campaña - {nombre_cda}"
        asunto = f"{nombre_cda} - Lo esperamos para su revisión"
        placa_frase = (
            f" hace tiempo no vemos la placa <strong>{placa_txt}</strong> y"
            if placa_txt
            else ""
        )
        body_html = f"""
    <p>Hola <strong>{html.escape(nombre_cliente)}</strong>,</p>
    <p>
        En <strong>{html.escape(nombre_cda)}</strong>{placa_frase} queremos volver a atenderle.
        Una revisión técnico-mecánica a tiempo le evita contratiempos en carretera.
    </p>
    {highlight}
    <p>Agendar su cita es sencillo:</p>
    {cta}
    <p>Si ya nos visitó o tiene cita, puede ignorar este mensaje.</p>
    <p><strong>¡Que tengas un excelente día!</strong></p>
    <p class="muted">
        Saludos,<br />
        El equipo de {html.escape(nombre_cda)}
    </p>
        """
        return asunto[:180], _render_email_corporativo(title=title, body_html=body_html, label=label)

    motivo_plain = _motivo_campana_en_oracion(etiqueta)
    motivo_oracion = html.escape(motivo_plain)
    title = f"Adelante su revisión - {nombre_cda}"
    label = f"Campaña - {nombre_cda}"
    asunto = f"{nombre_cda} — Adelante su revisión en {motivo_plain}"
    highlight = ""
    if placa_txt:
        highlight = f"""
    <div class="highlight">
        <p style="margin:0 0 6px 0;">📍 <strong>Placa:</strong> {placa_txt}</p>
        <p style="margin:0;">🔧 <strong>Servicio:</strong> Revisión técnico-mecánica</p>
    </div>
        """
    body_html = f"""
    <p>Hola <strong>{html.escape(nombre_cliente)}</strong>,</p>
    <p>
        Con motivo de {motivo_oracion}, en <strong>{html.escape(nombre_cda)}</strong>
        lo invitamos a adelantar su revisión técnico-mecánica. Hacerla ahora le evita
        filas y deja el vehículo listo para el camino.
    </p>
    {highlight}
    <p>Agendar su cita es sencillo:</p>
    {cta}
    <p>Si ya tiene cita o acaba de hacérsela, ignore este mensaje.</p>
    <p><strong>¡Que tengas un excelente día!</strong></p>
    <p class="muted">
        Saludos,<br />
        El equipo de {html.escape(nombre_cda)}
    </p>
    """
    return asunto[:180], _render_email_corporativo(title=title, body_html=body_html, label=label)


def generar_email_recordatorio_control_preventivo(
    nombre_cda: str,
    nombre_cliente: str,
    placa: str,
    tipo_servicio: str,
    fecha_sugerida: str,
    agendamiento_url: str | None = None,
    etapa: str = "proximo",
) -> str:
    """Recordatorio de control preventivo cuatrimestral. No mezcla RTM anual."""
    nombre_cda = _display_cda(nombre_cda)
    nombre_cliente = _display_cliente(nombre_cliente)
    vencida = (etapa or "proximo").strip().lower() == "vencido"
    if vencida:
        intro_html = f"""
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>
        En <strong>{nombre_cda}</strong> te recordamos que ya debió realizarse la
        <strong>revisión preventiva</strong> de tu vehículo.
    </p>
    <p>
        Una preventiva a tiempo ayuda a detectar novedades antes de que se vuelvan problemas mayores.
        Programa tu visita con nosotros:
    </p>
        """
        fecha_label = "Fecha prevista"
        title = f"Control preventivo vencido - {nombre_cda}"
        label = f"Preventiva vencida - {nombre_cda}"
        cierre = "Si ya la hiciste, puedes ignorar este mensaje. Si no, te esperamos pronto."
    else:
        intro_html = f"""
    <p>Hola <strong>{nombre_cliente}</strong>,</p>
    <p>
        En <strong>{nombre_cda}</strong> te estamos esperando para que realices tu
        <strong>revisión preventiva</strong>. No te quedes sin ella.
    </p>
    <p>
        El bienestar de tu vehículo no lo dejes al olvido: una revisión preventiva a tiempo
        te ayuda a detectar novedades antes de que se vuelvan problemas mayores.
    </p>
    <p>Programa tu visita y ven a hacer tu revisión preventiva con nosotros:</p>
        """
        fecha_label = "Fecha sugerida"
        title = f"Recordatorio de control preventivo - {nombre_cda}"
        label = f"Control preventivo - {nombre_cda}"
        cierre = "Gracias por confiar en nosotros. ¡Te esperamos pronto!"
    body_html = f"""
    {intro_html}
    <div class="highlight">
        <p style="margin:0 0 6px 0;">📍 <strong>Placa:</strong> {placa}</p>
        <p style="margin:0 0 6px 0;">🔧 <strong>Servicio:</strong> {tipo_servicio}</p>
        <p style="margin:0;"><strong>{fecha_label}:</strong> {fecha_sugerida}</p>
    </div>
    {(
        f'''
        <p style="text-align:center;">
            <a href="{agendamiento_url}" class="button">Agendar control preventivo</a>
        </p>
        <p class="muted" style="text-align:center; margin-top:8px;">
            Si el botón no abre, copia este enlace:
            <span style="word-break:break-all;">{agendamiento_url}</span>
        </p>
        '''
        if agendamiento_url
        else ''
    )}
    <p>{cierre}</p>
    <p class="muted">
        Saludos,<br />
        El equipo de {nombre_cda}
    </p>
    """
    return _render_email_corporativo(
        title=title,
        body_html=body_html,
        label=label,
    )


def generar_email_aprobacion_inspeccion_cliente(
    nombre_cda: str,
    nombre_cliente: str,
    placa: str,
) -> str:
    """Email al aprobar la inspección. Texto genérico: no mezcla RTM y preventiva."""
    safe_cda = html.escape(_display_cda(nombre_cda))
    safe_cliente = html.escape(_display_cliente(nombre_cliente))
    safe_placa = html.escape((placa or "").strip().upper())

    body_html = f"""
    <p>Hola <strong>{safe_cliente}</strong>,</p>
    <p>Recibe un cordial saludo de <strong>{safe_cda}</strong>.</p>
    <p>
        Tenemos una muy buena noticia: el vehículo de placa <strong>{safe_placa}</strong>
        <strong>aprobó</strong> la inspección.
    </p>
    <div class="highlight">
        ¡Felicitaciones! Nos alegra mucho poder compartir este resultado con usted.
        Gracias por confiar en nuestro trabajo.
    </div>
    <p>Fue un gusto atenderle. Lo esperamos de nuevo cuando nos necesite.</p>
    <p class="muted">
        Un saludo cordial,<br />
        <strong>Equipo {safe_cda}</strong>
    </p>
    """
    return _render_email_corporativo(
        title=f"¡Felicitaciones! {safe_placa} aprobó la inspección",
        body_html=body_html,
        label=f"Calidad - {safe_cda}",
    )


def generar_email_rechazo_reinspeccion_cliente(
    nombre_cda: str,
    nombre_cliente: str,
    placa: str,
    observacion_rechazo: str,
    *,
    correo_contacto_cda: str | None = None,
    telefono_contacto_cda: str | None = None,
    es_preventiva: bool = False,
) -> str:
    """Email de rechazo: RTM anual o preventiva, con las condiciones y ventana sin cobro."""
    safe_cda = html.escape(_display_cda(nombre_cda))
    safe_cliente = html.escape(_display_cliente(nombre_cliente))
    safe_placa = html.escape((placa or "").strip().upper())
    safe_obs = html.escape((observacion_rechazo or "").strip() or "Sin observación adicional registrada.")
    safe_correo = html.escape((correo_contacto_cda or "").strip())
    safe_tel = html.escape((telefono_contacto_cda or "").strip())

    if es_preventiva:
        titulo = f"Resultado de inspección preventiva - {safe_placa}"
        nombre_servicio = "inspección preventiva"
        ventana_sin_costo = "reingreso de preventiva sin costo"
        cupo_sin_cobro = "un (1) reingreso sin cobro"
    else:
        titulo = f"Resultado de inspección RTM - {safe_placa}"
        nombre_servicio = "inspección técnico-mecánica"
        ventana_sin_costo = "reinspección sin costo"
        cupo_sin_cobro = "una (1) reinspección sin cobro"

    contacto_block = ""
    if safe_correo or safe_tel:
        contacto_rows = []
        if safe_correo:
            contacto_rows.append(
                f'<p style="margin:0 0 6px 0;"><strong>Correo:</strong> <a href="mailto:{safe_correo}">{safe_correo}</a></p>'
            )
        if safe_tel:
            contacto_rows.append(f'<p style="margin:0;"><strong>Teléfono:</strong> {safe_tel}</p>')
        contacto_block = (
            '<div class="highlight" style="margin-top:14px;">'
            + "".join(contacto_rows)
            + "</div>"
        )

    body_html = f"""
    <p>Hola <strong>{safe_cliente}</strong>, 👋</p>
    <p>Recibe un cordial saludo de <strong>{safe_cda}</strong>.</p>
    <p>
        Te informamos que el vehículo de placa <strong>{safe_placa}</strong>
        <strong>no aprobó</strong> la {nombre_servicio} en esta oportunidad.
    </p>
    <p>
        Nuestro personal técnico <strong>ya te indicó de manera clara y detallada las razones del rechazo</strong>,
        para que puedas realizar las correcciones necesarias con tranquilidad.
    </p>
    <div class="highlight">
        Puedes presentarte nuevamente a <strong>{ventana_sin_costo}</strong> dentro de los
        <strong>15 días calendario</strong> siguientes al primer intento.<br/>
        Durante ese periodo, cuentas con <strong>{cupo_sin_cobro}</strong>.
    </div>
    <p><strong>Observación registrada en el sistema:</strong><br/>{safe_obs}</p>
    <p>Si deseas, estaremos atentos para orientarte en tu reingreso y acompañarte en el proceso.</p>
    {contacto_block}
    <p class="muted">
        Un saludo cordial,<br />
        <strong>Equipo {safe_cda}</strong>
    </p>
    """
    return _render_email_corporativo(
        title=titulo,
        body_html=body_html,
        label=f"Calidad - {safe_cda}",
    )
