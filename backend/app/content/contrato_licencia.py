"""
Contrato que se envía al correo del CDA cuando activa un plan pago.
No se envía en el demo. La aceptación es el pago y la activación de la licencia.
"""

CONTRATO_LICENCIA = """\
CONTRATO DE LICENCIAMIENTO DE SOFTWARE (SAAS), CONFIDENCIALIDAD Y ENCARGO DE TRATAMIENTO DE DATOS PERSONALES — CDASOFT

Entre los suscritos:

1. PROMETHEUS TECH S.A.S., sociedad comercial constituida conforme a las leyes de la República de Colombia, identificada con NIT 902057790-8, Matrícula Mercantil No. 162598, con domicilio en Palmira, Valle del Cauca, dirección CL 5A 31 30 SENDEROS DE LA ITALIA, correo gerencia@prometheustech.com.co, representada legalmente por Jesus Gonzalo Montilla L., mayor de edad, identificado con cédula de ciudadanía No. 14.698.115, en su calidad de gerente, quien en adelante se denomina EL PROVEEDOR; y

2. {razon_social}, registrado en CDASOFT con NIT {nit}, correo {correo}, representante {representante}, dirección {direccion}, quien en adelante se denomina EL CLIENTE o EL CDA.

EL CLIENTE acepta este contrato al pagar el plan y al activarse la licencia. EL PROVEEDOR queda obligado al enviar este texto al correo registrado del CDA. La factura electrónica del periodo es el soporte del pago. No se requiere firma manuscrita.

CLÁUSULA PRIMERA. OBJETO
EL PROVEEDOR otorga a EL CLIENTE una licencia de uso no exclusiva, intransferible y limitada a la vigencia del plan, sobre la plataforma CDASOFT (https://cdasoft.com.co), en modalidad de software como servicio y con un entorno aislado (tenant) para ese CDA.

El plan incluye recepción, agendamiento, tarifas, calidad, caja, tesorería, proveedores, contador, documentos, reportes y comunicaciones por correo electrónico. Nómina y SARLAFT solo operan si EL PROVEEDOR los habilita para este CDA. La transmisión de la nómina electrónica a la DIAN no hace parte de esta licencia mientras ese envío no esté habilitado. WhatsApp solo opera si EL CLIENTE configura su línea, y los mensajes salen con las plantillas aprobadas en Meta.

CLÁUSULA SEGUNDA. PLAN, SEDES Y VALOR
Plan contratado: {plan}.
Duración del plan: {duracion_dias} días. La licencia queda activa desde {inicio} hasta {fin}. Los días de prueba ya usados no se descuentan ni se suman a este periodo.
Sedes de esta licencia: {sedes}. El precio base incluye la sede principal y una sede anexa. Desde la tercera sede se cobra la tarifa de sede adicional de este plan.
Valor de este periodo, en pesos colombianos y antes de IVA:
- Precio base del plan: ${precio_base}
- Sedes adicionales cobradas: {sedes_adicionales} × ${precio_sede_adicional}
- Subtotal: ${subtotal}
- IVA (19 %): ${iva}
- Total: ${total}

Este valor se paga por anticipado. Contra el pago, EL PROVEEDOR emite la factura electrónica con trazabilidad ante la DIAN. El total de esta cláusula debe coincidir con esa factura. Un cambio posterior de precios en los Términos no modifica este periodo ya pagado. Salvo norma imperativa, el pago no es reembolsable una vez activada la licencia.

Las tarifas de sede adicional vigentes para cada plan, antes de IVA, son: Básico $250.000, Emprendedor $450.000 y Empresa $650.000. En esta licencia aplica la del plan contratado.

CLÁUSULA TERCERA. INFORMACIÓN DEL CDA
Toda la información que EL CLIENTE cargue o genere en su entorno es de su propiedad. Eso incluye clientes, conductores, propietarios, placas, teléfonos, correos, fotografías del vehículo, fotografías de la tarjeta de propiedad, registros de la revisión técnico-mecánica, información financiera y contable, proveedores y, cuando el módulo exista en su entorno, nómina y expedientes SARLAFT.

EL PROVEEDOR no adquiere propiedad ni autorización para comercializar esos datos.

CLÁUSULA CUARTA. CONFIDENCIALIDAD
EL PROVEEDOR guarda reserva sobre la información comercial, operativa, financiera y de clientes de EL CLIENTE alojada en CDASOFT. Esta obligación cubre a sus socios, administradores, empleados y contratistas.

Queda prohibido:

1. Vender, ceder, alquilar, intercambiar o licenciar las bases de datos o la información de las personas que acuden a EL CDA.
2. Compartir o cruzar esa información con otros centros de diagnóstico automotor, competidores, aseguradoras, intermediarios de SOAT o cualquier tercero que EL CLIENTE no haya autorizado por escrito.
3. Usarla para prospección comercial de EL PROVEEDOR, publicidad de terceros o cualquier fin distinto de prestar CDASOFT.
4. Entrar al entorno de EL CLIENTE para consultar o extraer esa información, salvo en los casos de esta cláusula.

Sí está permitido, y no incumple esta cláusula:

1. Tratar los datos para ejecutar las funciones que EL CLIENTE usa o ordena en la plataforma, incluido el envío de facturas, encuestas y recordatorios que el propio CDA configura.
2. Transmitir solo los datos necesarios a estos encargados de una función concreta: Factus, para facturación electrónica y documento soporte; Meta, para WhatsApp cuando EL CLIENTE configuró la línea; el servidor de correo de la plataforma, para los mensajes que EL CLIENTE envía; y OpenSanctions, para consulta de listas solo si el módulo SARLAFT está habilitado.
3. Alojar y respaldar la información en los servidores del servicio.
4. Atender un soporte pedido por EL CLIENTE, conservar copias de seguridad y proteger la seguridad de la plataforma.
5. Entregar información cuando lo ordene una autoridad judicial o administrativa competente.

La reserva rige durante el contrato y se mantiene después de terminado mientras EL PROVEEDOR conserve la información, y en todo caso durante diez (10) años contados desde la terminación.

CLÁUSULA QUINTA. ENCARGO DE TRATAMIENTO DE DATOS PERSONALES
Para la Ley 1581 de 2012 y el Decreto 1377 de 2013:

1. EL CLIENTE es el responsable del tratamiento de los datos de sus clientes finales, trabajadores y proveedores. Garantiza que tiene la autorización previa, expresa e informada del titular, y que conserva la prueba. La autorización que CDASOFT genera en recepción cubre al conductor o propietario e informa este encargo. Para trabajadores y proveedores, la autorización la obtiene EL CLIENTE.
2. EL PROVEEDOR es encargado. Trata esos datos solo por instrucción de EL CLIENTE, para prestar la licencia, con medidas de seguridad y aislamiento entre entornos. No los usa para fines propios.
3. EL CLIENTE conoce y autoriza que la información se aloja en servidores en la nube ubicados en los Estados Unidos de América, con cifrado en el envío y acceso restringido, solo para operar CDASOFT.

CLÁUSULA SEXTA. AISLAMIENTO Y SOPORTE
EL PROVEEDOR mantiene separación lógica entre los entornos de los distintos CDA, de modo que un usuario de otro establecimiento no pueda ver la información de EL CLIENTE. Durante la vigencia del plan presta soporte por el correo gerencia@prometheustech.com.co y por los canales publicados en la plataforma. Puede hacer ventanas de mantenimiento, procurando avisar y reducir la interrupción. Este contrato no promete un porcentaje de disponibilidad.

CLÁUSULA SÉPTIMA. TERMINACIÓN Y ENTREGA DE LA INFORMACIÓN
La licencia termina al vencer el periodo pagado si no se renueva, o antes si las dos partes lo acuerdan por escrito. Al terminar, EL CLIENTE tiene treinta (30) días calendario para descargar los reportes y documentos que la plataforma permita y para pedir la exportación de sus bases y archivos. EL PROVEEDOR entrega esa exportación dentro de ese plazo. Después puede suprimir de forma segura lo que no deba conservar por ley. Si EL CLIENTE lo pide, EL PROVEEDOR confirma por escrito, al correo del CDA, que hizo esa supresión.

CLÁUSULA OCTAVA. PROPIEDAD DEL SOFTWARE
El código, el diseño, la arquitectura, la marca CDASOFT y los demás elementos de la plataforma son de PROMETHEUS TECH S.A.S. EL CLIENTE no copia, descompila, hace ingeniería inversa ni cede el acceso a terceros. La licencia se acaba con el periodo pagado.

CLÁUSULA NOVENA. RELACIÓN CON LOS TÉRMINOS Y LEY APLICABLE
Los Términos y Condiciones publicados en https://cdasoft.com.co/terminos complementan este contrato. Si hay diferencia sobre la propiedad de la información del CDA, la confidencialidad o el encargo de datos, prevalece este contrato. Si hay diferencia sobre el precio de este periodo, prevalecen esta cláusula segunda y la factura electrónica.

Este contrato se rige por las leyes de la República de Colombia. Cualquier diferencia se intenta resolver de común acuerdo durante quince (15) días hábiles. Si no hay acuerdo, conoce la justicia ordinaria de Colombia, con domicilio en Palmira, Valle del Cauca.

Este texto se envió al correo {correo} el {fecha_envio}.

EL PROVEEDOR
PROMETHEUS TECH S.A.S.
NIT 902057790-8
Jesus Gonzalo Montilla L.
C.C. 14.698.115
Gerente y representante legal

EL CLIENTE
{razon_social}
NIT {nit}
{representante}
Aceptación: pago y activación de la licencia {plan} el {inicio}
"""
