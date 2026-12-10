export type LegalBlock =
  | { type: 'p'; text: string }
  | { type: 'list'; items: string[] }
  | { type: 'table'; headers: string[]; rows: string[][] };

export interface LegalSection {
  title: string;
  blocks: LegalBlock[];
}

export interface LegalDocument {
  id: 'terminos' | 'politica-de-datos' | 'aviso-de-privacidad';
  path: string;
  navLabel: string;
  kicker: string;
  title: string;
  meta: string;
  intro: string[];
  sections: LegalSection[];
  closing: string;
}

export const LEGAL_DOCUMENTS: LegalDocument[] = [
  {
    id: 'terminos',
    path: '/terminos',
    navLabel: 'Términos y Condiciones',
    kicker: 'Documento contractual y regulatorio',
    title: 'Términos y Condiciones de Uso de la Plataforma CDASOFT',
    meta: 'Última actualización: diciembre de 2026 · Portal oficial: https://cdasoft.com.co',
    intro: [
      'Titular de la plataforma: PROMETHEUS TECH S.A.S., sociedad comercial constituida conforme a las leyes de la República de Colombia, identificada con NIT 902057790-8, Matrícula Mercantil No. 162598, con domicilio principal en CL 5A 31 30 SENDEROS DE LA ITALIA, Palmira, Valle del Cauca, correo electrónico de notificaciones legales gerencia@prometheustech.com.co y teléfono comercial 3235492939 (en adelante, «EL PROVEEDOR»).',
    ],
    sections: [
      {
        title: '1. Objeto y aceptación',
        blocks: [
          {
            type: 'p',
            text: 'Los presentes Términos y Condiciones (en adelante, los «Términos») regulan el acceso, licenciamiento y uso de la plataforma tecnológica en la nube denominada CDASOFT (https://cdasoft.com.co), un sistema integral bajo modalidad Software as a Service (SaaS) y arquitectura multitenant diseñado para la gestión administrativa, operativa, comercial y de cumplimiento de Centros de Diagnóstico Automotor (en adelante, «EL CLIENTE» o «EL CDA»).',
          },
          {
            type: 'p',
            text: 'Al completar el formulario de creación de cuenta («Crear CDA»), seleccionar un plan de suscripción o iniciar sesión en la plataforma, EL CLIENTE declara contar con capacidad legal suficiente para contratar en nombre de la persona jurídica registrada y acepta de manera expresa, libre e íntegra estos Términos.',
          },
        ],
      },
      {
        title: '2. Alcance del servicio y módulos funcionales',
        blocks: [
          {
            type: 'p',
            text: 'CDASOFT pone a disposición de EL CLIENTE un entorno lógico aislado (tenant) personalizado con la identidad de su CDA. Los tres planes de pago incluyen los mismos módulos. Nómina, SARLAFT y WhatsApp no quedan activos por el solo hecho de crear el CDA.',
          },
          {
            type: 'list',
            items: [
              'Operación y atención al usuario: Recepción (registro de vehículos y clientes para la inspección RTM, fotografías del vehículo y de la tarjeta de propiedad), Agendamiento (citas por enlace público y control de check-in), Tarifas (tarifas RTM y comisiones SOAT) y Calidad (encuestas de satisfacción y comentarios).',
              'Gestión financiera, contable y documental: Caja (cobros, apertura y cierre), Tesorería (caja fuerte y gestión centralizada del dinero), Proveedores (catálogo para egresos y documento soporte), Contador (información exógena y procesos contables), Documentos (biblioteca para carga, consulta y descarga) y Reportes.',
              'Comunicaciones: correo electrónico para facturas, recordatorios de vencimiento y campañas. WhatsApp solo cuando el CDA configura su línea; los mensajes salen con las plantillas aprobadas en Meta, no como texto libre.',
              'Módulos que EL PROVEEDOR habilita por separado, apagados al crear el CDA: SARLAFT (casos, consulta de listas y trazabilidad) y Nómina (liquidación mensual y desprendibles). La transmisión de la nómina electrónica a la DIAN no hace parte del servicio mientras ese envío no esté habilitado para el CDA.',
            ],
          },
        ],
      },
      {
        title: '3. Planes, sedes, tarifas y modalidad prepago',
        blocks: [
          {
            type: 'p',
            text: 'Al crear el CDA, la cuenta inicia en un periodo de prueba de quince (15) días, sin costo y sin factura de licencia. Si al vencer ese periodo EL CLIENTE no contrata un plan, el acceso se advierte durante cinco (5) días adicionales y, cumplidos estos, puede suspenderse hasta que se active un plan de pago. Las sedes registradas durante la prueba se cobran, según la tabla siguiente, solo cuando se contrata el plan.',
          },
          {
            type: 'table',
            headers: ['Plan', 'Duración', 'Precio del periodo', 'Sedes incluidas', 'Sede adicional desde la 3.ª'],
            rows: [
              ['Básico', '90 días', '$450.000 más IVA', 'Principal + 1 anexa', '$250.000 más IVA'],
              ['Emprendedor', '180 días', '$850.000 más IVA', 'Principal + 1 anexa', '$450.000 más IVA'],
              ['Empresa', '365 días', '$1.500.000 más IVA', 'Principal + 1 anexa', '$650.000 más IVA'],
            ],
          },
          {
            type: 'p',
            text: 'Los precios están expresados en pesos colombianos (COP), antes de IVA. El IVA aplicable es el vigente, hoy del 19 %. El pago del periodo se hace por anticipado y contra este se emite la factura electrónica con trazabilidad ante la DIAN. El precio que muestra la pantalla al contratar debe coincidir con esta tabla. Un cambio de precio no modifica un periodo ya pagado: aplica en la renovación siguiente. Salvo disposición legal imperativa en contrario, los pagos de periodos prepagados no son reembolsables una vez activada la licencia.',
          },
        ],
      },
      {
        title: '4. Obligaciones y responsabilidades del CDA',
        blocks: [
          { type: 'p', text: 'En virtud de la relación contractual, EL CLIENTE se obliga a:' },
          {
            type: 'list',
            items: [
              'Suministrar información veraz, exacta y actualizada en el registro del CDA (razón social, NIT, representante legal, número de sedes y datos tributarios).',
              'Custodiar la confidencialidad de las credenciales de acceso de sus administradores y usuarios internos, asumiendo plena responsabilidad por toda operación realizada bajo sus cuentas.',
              'Garantizar que cuenta con la autorización previa, expresa e informada de sus clientes finales (conductores y propietarios de vehículos), trabajadores y proveedores para recolectar, almacenar y procesar sus datos personales, fotografías del vehículo, fotografías de la tarjeta de propiedad y documentos, y para enviarles comunicaciones por correo electrónico y, si configuró la línea, por las plantillas de WhatsApp.',
              'Verificar la exactitud de la información contable, tributaria, de nómina, facturación electrónica y reportes SARLAFT generados o transmitidos mediante la plataforma. CDASOFT es una herramienta tecnológica de gestión y no sustituye la asesoría contable, tributaria, jurídica ni de oficial de cumplimiento del CDA.',
            ],
          },
        ],
      },
      {
        title: '5. Propiedad intelectual',
        blocks: [
          {
            type: 'p',
            text: 'Todo el código fuente, arquitectura multitenant, interfaces gráficas, estructuras de bases de datos, algoritmos, marcas, logotipos y documentación técnica de CDASOFT son propiedad exclusiva de PROMETHEUS TECH S.A.S. EL CLIENTE recibe únicamente una licencia de uso no exclusiva, intransferible, revocable y limitada a la vigencia del plan contratado. Por su parte, EL CLIENTE conserva la titularidad exclusiva sobre los datos, registros y archivos que cargue o genere dentro de su entorno privado (tenant). EL PROVEEDOR trata esos datos solo para prestar CDASOFT, siguiendo las instrucciones de EL CLIENTE, y no los vende.',
          },
        ],
      },
      {
        title: '6. Disponibilidad, seguridad y mantenimiento',
        blocks: [
          {
            type: 'p',
            text: 'EL PROVEEDOR implementa medidas técnicas, administrativas y de aislamiento lógico entre tenants para proteger la integridad y confidencialidad de la información alojada en servidores en la nube ubicados en los Estados Unidos de América. EL PROVEEDOR podrá realizar ventanas de mantenimiento programado o actualizaciones de mejora, procurando notificar previamente a EL CLIENTE y minimizar cualquier interrupción del servicio.',
          },
        ],
      },
      {
        title: '7. Terminación, suspensión y portabilidad de datos',
        blocks: [
          {
            type: 'list',
            items: [
              'Mora, prueba vencida o no renovación: al vencimiento del periodo prepagado sin renovación, o al terminar la prueba sin contratar un plan, el acceso operativo a los módulos de CDASOFT puede suspenderse.',
              'Exportación y eliminación: durante los treinta (30) días calendario siguientes a la terminación o al vencimiento, EL CLIENTE puede descargar los reportes y documentos que la plataforma permita y solicitar a EL PROVEEDOR la exportación de sus bases de datos y archivos. EL PROVEEDOR entrega esa exportación dentro de ese plazo. Vencido el término, podrá eliminar de forma segura la información del tenant, salvo la que deba conservarse por mandato legal.',
            ],
          },
        ],
      },
      {
        title: '8. Limitación de responsabilidad',
        blocks: [
          {
            type: 'p',
            text: 'EL PROVEEDOR no será responsable por: (i) fallas de conectividad a internet de EL CLIENTE o interrupciones atribuibles a servicios de terceros (DIAN, operadores de telefonía, plataformas de mensajería/WhatsApp o listas públicas de consulta); (ii) sanciones administrativas, tributarias o de tránsito derivadas de datos erróneos ingresados por el personal del CDA; ni (iii) daños indirectos o lucro cesante. En todo caso, la responsabilidad máxima acumulada de EL PROVEEDOR frente a EL CLIENTE se limitará al valor efectivamente pagado por este último durante los últimos doce (12) meses de licencia.',
          },
        ],
      },
      {
        title: '9. Legislación aplicable y solución de controversias',
        blocks: [
          {
            type: 'p',
            text: 'Estos Términos se rigen íntegramente por las leyes de la República de Colombia. Cualquier diferencia derivada de su interpretación o ejecución se resolverá inicialmente mediante arreglo directo entre las partes durante un término de quince (15) días hábiles; de no lograrse acuerdo, se someterá a la justicia ordinaria de Colombia con domicilio en Palmira, Valle del Cauca.',
          },
        ],
      },
      {
        title: '10. Actualización de los Términos',
        blocks: [
          {
            type: 'p',
            text: 'EL PROVEEDOR puede actualizar estos Términos publicando la nueva versión en https://cdasoft.com.co. Los cambios de precio aplican en la renovación siguiente y no alteran un periodo ya pagado. El uso de la plataforma después de la publicación implica la aceptación de los demás cambios. La versión vigente es la que muestra esta página.',
          },
        ],
      },
    ],
    closing: 'PROMETHEUS TECH S.A.S. — NIT 902057790-8. Palmira, Valle del Cauca, Colombia · gerencia@prometheustech.com.co',
  },
  {
    id: 'politica-de-datos',
    path: '/politica-de-datos',
    navLabel: 'Política de Tratamiento de Datos',
    kicker: 'Cumplimiento Ley Estatutaria 1581 de 2012',
    title: 'Política de Tratamiento de Datos Personales',
    meta: 'Plataforma: CDASOFT (https://cdasoft.com.co) · Vigencia: diciembre de 2026',
    intro: [
      'PROMETHEUS TECH S.A.S., en estricto cumplimiento de la Ley Estatutaria 1581 de 2012, el Decreto Reglamentario 1377 de 2013 (compilado en el Decreto Único Reglamentario 1074 de 2015) y demás normas concordantes sobre Protección de Datos Personales en la República de Colombia, adopta la presente Política de Tratamiento de Datos Personales aplicable al ecosistema tecnológico CDASOFT.',
    ],
    sections: [
      {
        title: '1. Identificación del responsable y/o encargado',
        blocks: [
          {
            type: 'table',
            headers: ['Campo institucional', 'Información oficial'],
            rows: [
              ['Razón social', 'PROMETHEUS TECH S.A.S.'],
              ['NIT y matrícula mercantil', 'NIT 902057790-8 · Matrícula No. 162598'],
              ['Domicilio y dirección', 'CL 5A 31 30 SENDEROS DE LA ITALIA, Palmira, Valle del Cauca, Colombia'],
              ['Correo electrónico oficial', 'gerencia@prometheustech.com.co'],
              ['Teléfono de contacto', '3235492939'],
            ],
          },
        ],
      },
      {
        title: '2. Roles en el tratamiento de datos (arquitectura multitenant)',
        blocks: [
          {
            type: 'p',
            text: 'Dada la arquitectura multitenant de CDASOFT, PROMETHEUS TECH S.A.S. actúa bajo dos calidades jurídicas claramente diferenciadas:',
          },
          {
            type: 'list',
            items: [
              'Como Responsable del Tratamiento: respecto de los datos personales de representantes legales, administradores, contactos comerciales y usuarios corporativos de los Centros de Diagnóstico Automotor (CDA) que se registran, contratan licencias o solicitan soporte técnico en CDASOFT.',
              'Como Encargado del Tratamiento: respecto de los datos personales de terceros que cada CDA registra, almacena o gestiona dentro de su espacio privado (tenant), tales como clientes finales del CDA (conductores y propietarios de vehículos), trabajadores del CDA (nómina) y proveedores. En estos casos, el CDA es el único Responsable del Tratamiento y PROMETHEUS TECH S.A.S. trata los datos exclusivamente por cuenta y siguiendo las instrucciones automatizadas del CDA dentro de la plataforma.',
            ],
          },
        ],
      },
      {
        title: '3. Categorías de datos personales tratados',
        blocks: [
          {
            type: 'list',
            items: [
              'Datos de usuarios del CDA (Responsable Prometheus Tech): nombres y apellidos, número de identificación o NIT, cargo, correo electrónico corporativo, teléfono celular, dirección comercial e historial de acceso y facturación.',
              'Datos gestionados por el CDA (Encargado Prometheus Tech): nombres y apellidos, tipo y número de identificación, teléfono celular, correo electrónico, dirección, datos técnicos y placa del vehículo, fotografías del vehículo y de la tarjeta de propiedad tomadas en recepción, información de facturación electrónica, registros de cumplimiento SARLAFT cuando ese módulo está habilitado, datos laborales de nómina cuando ese módulo está habilitado, y datos de proveedores.',
            ],
          },
        ],
      },
      {
        title: '4. Finalidades del tratamiento',
        blocks: [
          { type: 'p', text: 'A. Cuando PROMETHEUS TECH S.A.S. actúa como Responsable:' },
          {
            type: 'list',
            items: [
              'Gestionar el registro, creación del entorno (tenant), configuración de sedes y administración de cuentas de acceso en CDASOFT.',
              'Ejecutar la relación contractual, procesar pagos de planes prepago, emitir facturación electrónica ante la DIAN y gestionar renovaciones.',
              'Brindar soporte técnico, atención de incidentes, capacitación y comunicaciones sobre actualizaciones o seguridad de la plataforma.',
              'Cumplir obligaciones legales, contables, fiscales y requerimientos de autoridades administrativas o judiciales.',
            ],
          },
          { type: 'p', text: 'B. Cuando PROMETHEUS TECH S.A.S. actúa como Encargado (por cuenta del CDA):' },
          {
            type: 'list',
            items: [
              'Proveer la infraestructura tecnológica para que el CDA registre clientes y vehículos en recepción, gestione citas y controle su operación diaria.',
              'Generar en recepción, a nombre del CDA, la autorización de tratamiento de datos del conductor o propietario. Ese formato informa que PROMETHEUS TECH S.A.S. trata los datos como encargado y que el alojamiento puede estar en servidores en los Estados Unidos.',
              'Facilitar la emisión de facturación electrónica, documentos soporte y trazabilidad contable del CDA, y las liquidaciones de nómina cuando ese módulo está habilitado.',
              'Ejecutar la consulta de listas y la trazabilidad de riesgo cuando el módulo SARLAFT del CDA está habilitado.',
              'Enviar facturas, encuestas de calidad y recordatorios de vencimiento de Revisión Técnico-Mecánica (RTM) o SOAT por correo electrónico, en nombre del CDA. Por WhatsApp, solo si el CDA configuró su línea y mediante las plantillas aprobadas.',
            ],
          },
        ],
      },
      {
        title: '5. Autorización del titular y responsabilidad del CDA',
        blocks: [
          {
            type: 'p',
            text: 'Cuando el CDA registra un conductor o propietario en recepción, CDASOFT genera la autorización a nombre del CDA. Esa autorización informa que PROMETHEUS TECH S.A.S. trata los datos como encargado y que el alojamiento puede estar en servidores en los Estados Unidos. Para trabajadores y proveedores, el CDA garantiza que obtuvo su propia autorización previa, expresa e informada, conforme al artículo 9 de la Ley 1581 de 2012, y que conserva la prueba.',
          },
        ],
      },
      {
        title: '6. Seguridad y transferencia internacional de datos',
        blocks: [
          {
            type: 'p',
            text: 'Los datos tratados en CDASOFT se almacenan en servidores dedicados en la nube (VPS) ubicados en centros de datos en los Estados Unidos de América, bajo estrictos controles de seguridad informática, cifrado en tránsito (HTTPS/TLS), control de acceso por roles y aislamiento lógico entre los entornos (tenants) de cada CDA.',
          },
          {
            type: 'p',
            text: 'Esa transmisión la ordena el CDA, como responsable, a PROMETHEUS TECH S.A.S., como encargado, solo para el alojamiento, el respaldo y el procesamiento técnico del servicio. El conductor, el trabajador o el proveedor del CDA no acepta esta Política: la autorización que le corresponde es la que obtiene el CDA, incluida la que CDASOFT genera en recepción. El CDA, al crear la cuenta y usar la plataforma, autoriza esa transmisión hacia servidores en los Estados Unidos.',
          },
          {
            type: 'p',
            text: 'Para funciones concretas, los datos estrictamente necesarios pueden transmitirse a estos subencargados: Factus, para la facturación electrónica y el documento soporte; Meta, para WhatsApp cuando el CDA tiene la línea configurada; el servidor de correo de la plataforma; y OpenSanctions, para la consulta de listas cuando el módulo SARLAFT está habilitado. Esos proveedores tratan los datos solo para esa función.',
          },
        ],
      },
      {
        title: '7. Derechos de los titulares (derechos ARCO)',
        blocks: [
          {
            type: 'p',
            text: 'De conformidad con el artículo 8 de la Ley 1581 de 2012, todo titular de datos personales tiene derecho a: (i) conocer, actualizar y rectificar sus datos personales frente a los Responsables o Encargados; (ii) solicitar prueba de la autorización otorgada; (iii) ser informado respecto del uso dado a sus datos; (iv) presentar quejas ante la Superintendencia de Industria y Comercio (SIC) por infracciones a la ley; y (v) revocar la autorización y/o solicitar la supresión del dato cuando no se respeten los principios, derechos y garantías constitucionales y legales, siempre que no exista un deber legal o contractual que impida su eliminación.',
          },
        ],
      },
      {
        title: '8. Procedimiento para consultas y reclamos',
        blocks: [
          {
            type: 'p',
            text: 'Usuarios directos de CDASOFT (administradores o representantes de un CDA): pueden ejercer sus derechos enviando solicitud al correo gerencia@prometheustech.com.co o mediante comunicación escrita a CL 5A 31 30 SENDEROS DE LA ITALIA, Palmira, Valle del Cauca, indicando nombre completo, número de identificación, descripción de la solicitud y datos de contacto. Las consultas se atienden en diez (10) días hábiles, prorrogables hasta por cinco (5) días hábiles más si se informa al titular antes del vencimiento. Los reclamos se atienden en quince (15) días hábiles, prorrogables hasta por ocho (8) días hábiles en la misma condición. Los plazos se cuentan desde el día siguiente al recibo.',
          },
          {
            type: 'p',
            text: 'Clientes finales, trabajadores o proveedores de un CDA específico: deben dirigir su solicitud directamente al CDA con el cual sostuvieron relación comercial o laboral, dado que dicho CDA es el Responsable del Tratamiento de su información. Sin perjuicio de ello, si se recibe una comunicación en gerencia@prometheustech.com.co, PROMETHEUS TECH S.A.S. dará traslado inmediato al CDA correspondiente para su trámite oportuno.',
          },
        ],
      },
      {
        title: '9. Vigencia',
        blocks: [
          {
            type: 'p',
            text: 'La presente Política rige a partir de su publicación en https://cdasoft.com.co. Los datos personales permanecerán almacenados durante el tiempo necesario para cumplir las finalidades descritas y las obligaciones legales, contables o contractuales aplicables.',
          },
        ],
      },
    ],
    closing:
      'PROMETHEUS TECH S.A.S. — NIT 902057790-8. Rompiendo barreras, construyendo futuro · Palmira, Valle del Cauca, Colombia',
  },
  {
    id: 'aviso-de-privacidad',
    path: '/aviso-de-privacidad',
    navLabel: 'Aviso de Privacidad',
    kicker: 'Información al titular · Decreto 1377 de 2013',
    title: 'Aviso de Privacidad Oficial',
    meta: 'Plataforma: https://cdasoft.com.co · Entidad: PROMETHEUS TECH S.A.S. (NIT 902057790-8)',
    intro: [
      'PROMETHEUS TECH S.A.S., sociedad comercial identificada con NIT 902057790-8, con domicilio principal en CL 5A 31 30 SENDEROS DE LA ITALIA, Palmira, Valle del Cauca, Colombia, correo electrónico gerencia@prometheustech.com.co y teléfono 3235492939, informa a los usuarios, representantes de Centros de Diagnóstico Automotor (CDA) y titulares de datos personales que recolecta, almacena, usa y procesa datos personales a través de la plataforma CDASOFT (https://cdasoft.com.co) conforme a lo dispuesto en la Ley 1581 de 2012 y el Decreto 1377 de 2013.',
    ],
    sections: [
      {
        title: '1. Finalidades del tratamiento',
        blocks: [
          {
            type: 'list',
            items: [
              'Gestión de cuentas y licencias SaaS: crear y administrar los entornos privados (tenants) de cada CDA, activar sedes, facturar electrónicamente los planes prepago y brindar soporte técnico especializado.',
              'Operación por cuenta del CDA: registro en recepción de vehículos y conductores, agendamiento, facturación electrónica, caja, tesorería, documentos y reportes. Nómina y SARLAFT solo si PROMETHEUS TECH S.A.S. los habilitó para ese CDA. Los recordatorios por correo están disponibles; los de WhatsApp, cuando el CDA configura su línea, y salen con plantilla aprobada.',
              'Infraestructura y seguridad: alojar y respaldar la información en servidores en la nube ubicados en los Estados Unidos de América bajo controles de seguridad, cifrado y aislamiento lógico entre cuentas.',
            ],
          },
        ],
      },
      {
        title: '2. Distinción de roles (responsable frente a encargado)',
        blocks: [
          {
            type: 'table',
            headers: ['Titular de los datos', 'Responsable', 'Encargado'],
            rows: [
              [
                'Representantes legales, administradores y usuarios corporativos del CDA',
                'PROMETHEUS TECH S.A.S.',
                'Proveedores de infraestructura tecnológica',
              ],
              [
                'Clientes finales del CDA (conductores/propietarios), empleados y proveedores del CDA',
                'El CDA respectivo',
                'PROMETHEUS TECH S.A.S. (mediante CDASOFT)',
              ],
            ],
          },
        ],
      },
      {
        title: '3. Derechos del titular y canales de atención',
        blocks: [
          {
            type: 'p',
            text: 'Como titular de datos personales, usted tiene derecho a conocer, actualizar, rectificar y suprimir sus datos, solicitar prueba de la autorización otorgada, ser informado sobre el uso dado a su información, revocar la autorización cuando proceda y presentar quejas ante la Superintendencia de Industria y Comercio (SIC).',
          },
          {
            type: 'p',
            text: 'Para ejercer sus derechos frente a PROMETHEUS TECH S.A.S., o para consultar la Política de Tratamiento de Datos Personales completa, puede escribir al correo electrónico gerencia@prometheustech.com.co o dirigirse a la sede en CL 5A 31 30 SENDEROS DE LA ITALIA, Palmira, Valle del Cauca. Si usted es cliente final, trabajador o proveedor de un CDA específico, deberá dirigir su solicitud directamente al CDA con el cual tuvo relación comercial o laboral.',
          },
        ],
      },
    ],
    closing: 'PROMETHEUS TECH S.A.S. · Aviso de Privacidad CDASOFT',
  },
];

export function legalDocumentById(id: string): LegalDocument | undefined {
  return LEGAL_DOCUMENTS.find((doc) => doc.id === id);
}
