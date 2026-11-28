import apiClient, { apiBaseUrl } from './client';

export interface MovimientoTesoreria {
  id: string;
  tipo: 'ingreso' | 'egreso';
  categoria_ingreso?: string;
  categoria_egreso?: string;
  monto: number;
  concepto: string;
  /** Egresos: persona o entidad pagada (columna dedicada). */
  beneficiario?: string | null;
  /** Egresos: tipo de documento del beneficiario. */
  beneficiario_tipo_identificacion?: string | null;
  /** Egresos: número del documento (cédula, NIT, etc.). */
  beneficiario_numero_identificacion?: string | null;
  beneficiario_direccion?: string | null;
  beneficiario_email?: string | null;
  beneficiario_telefono?: string | null;
  beneficiario_factus_municipality_id?: number | null;
  proveedor_catalogo_id?: string | null;
  metodo_pago: string;
  origen_caja_id?: string;
  numero_comprobante?: string;
  fecha_movimiento: string;
  created_at: string;
  created_by: string;
  anulado?: boolean;
  motivo_anulacion?: string | null;
  fecha_anulacion?: string | null;
  tiene_factura_soporte?: boolean;
  factura_soporte_nombre?: string | null;
}

export interface ResumenTesoreria {
  saldo_actual: number;
  total_ingresos: number;
  total_egresos: number;
  cantidad_movimientos: number;
  ingresos_por_categoria: Record<string, number>;
  egresos_por_categoria: Record<string, number>;
  saldo_bajo_umbral: boolean;
  umbral_minimo: number;
}

export interface DesgloseSaldo {
  desglose: Record<string, number>;
  total: number;
  fecha_calculo: string;
}

/** Respuesta de /tesoreria/desglose-efectivo */
export interface DesgloseEfectivoTesoreriaResponse {
  desglose: Record<string, number>;
  /** Suma contable de todos los movimientos en efectivo (igual que desglose-saldo → efectivo). */
  total_efectivo: number;
  /** Suma según denominaciones registradas; puede ser menor si hay movimientos antiguos sin desglose. */
  total_desglosado: number;
  fecha_calculo: string;
}

export interface RecaudoDestinoTotales {
  cuenta_principal: number;
  nequi: number;
  daviplata: number;
}

export interface RecaudoResumen {
  fecha: string;
  fecha_desde?: string;
  fecha_hasta?: string;
  total: number;
  por_destino: RecaudoDestinoTotales;
  cuenta_principal_desglose: {
    datafono: number;
    transferencia: number;
    barrido?: number;
    comision_datafono?: number;
  };
  saldos: RecaudoDestinoTotales;
  conciliacion_datafono: {
    bruto: number;
    comision: number;
    neto: number;
    conciliado: boolean;
  };
  cuenta_principal_nombre?: string;
}

export interface RecaudoMovimiento {
  id: string;
  destino: string;
  origen: string;
  tipo?: string;
  monto: number;
  concepto: string;
  numero_comprobante?: string | null;
  grupo_id?: string | null;
  fecha_movimiento: string;
  vehiculo_id?: string | null;
  placa?: string | null;
  caja_id?: string | null;
  anulado?: boolean;
  movimiento_tesoreria_id?: string | null;
}

export interface ConfiguracionTesoreria {
  id: string;
  saldo_minimo_alerta: number;
  notificar_saldo_bajo: boolean;
  email_notificacion?: string;
  updated_at: string;
}

export interface Categoria {
  value: string;
  label: string;
}

export interface CategoriasResponse {
  ingresos: Categoria[];
  egresos: Categoria[];
  metodos_pago: Categoria[];
}

async function fetchComprobanteEgresoPdf(
  movimientoId: string,
  opts?: { consolidarTodas?: boolean; sucursalId?: string },
): Promise<{ blob: Blob; filename: string }> {
  const token = localStorage.getItem('access_token');
  if (!token) {
    throw new Error('No hay token de autenticación');
  }

  const params = new URLSearchParams();
  if (opts?.consolidarTodas) params.set('consolidar_todas', 'true');
  if (opts?.sucursalId?.trim()) params.set('sucursal_id', opts.sucursalId.trim());
  const qs = params.toString() ? `?${params.toString()}` : '';

  const response = await fetch(
    `${apiBaseUrl}/tesoreria/movimientos/${movimientoId}/comprobante${qs}`,
    {
      method: 'GET',
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  );

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const ct = response.headers.get('content-type') || '';
      if (ct.includes('application/json')) {
        const err = await response.json();
        if (err?.detail !== undefined) {
          detail =
            typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
        }
      }
    } catch {
      /* ignorar parseo */
    }
    throw new Error(detail);
  }

  const blob = await response.blob();
  const contentDisposition = response.headers.get('content-disposition');
  let filename = `Comprobante_Egreso_${movimientoId}.pdf`;

  if (contentDisposition) {
    const filenameMatch = contentDisposition.match(/filename="?(.+)"?/i);
    if (filenameMatch && filenameMatch[1]) {
      filename = filenameMatch[1];
    }
  }

  return { blob, filename };
}

export const tesoreriaApi = {
  // Movimientos
  crearMovimiento: async (data: any): Promise<MovimientoTesoreria> => {
    const response = await apiClient.post<MovimientoTesoreria>('/tesoreria/movimientos', data);
    return response.data;
  },

  listarMovimientos: async (params?: {
    tipo?: string;
    categoria?: string;
    fecha_desde?: string;
    fecha_hasta?: string;
    metodo_pago?: string;
    limit?: number;
    consolidar_todas?: boolean;
    /** true = solo vigentes (excluye anulados). false = incluye anulados. */
    solo_activos?: boolean;
  }): Promise<MovimientoTesoreria[]> => {
    const response = await apiClient.get<MovimientoTesoreria[]>('/tesoreria/movimientos', { params });
    return response.data;
  },

  anularMovimiento: async (
    movimientoId: string,
    params?: { consolidar_todas?: boolean },
    body?: { motivo?: string }
  ): Promise<MovimientoTesoreria> => {
    const response = await apiClient.post<MovimientoTesoreria>(
      `/tesoreria/movimientos/${movimientoId}/anular`,
      body ?? {},
      { params }
    );
    return response.data;
  },

  obtenerMovimiento: async (id: string): Promise<MovimientoTesoreria> => {
    const response = await apiClient.get<MovimientoTesoreria>(`/tesoreria/movimientos/${id}`);
    return response.data;
  },

  // Saldo y resumen
  obtenerSaldoActual: async (params?: { consolidar_todas?: boolean }): Promise<{
    saldo_actual: number;
    fecha_calculo: string;
  }> => {
    const response = await apiClient.get('/tesoreria/saldo-actual', { params });
    return response.data;
  },

  obtenerResumen: async (params?: {
    fecha_desde?: string;
    fecha_hasta?: string;
    consolidar_todas?: boolean;
  }): Promise<ResumenTesoreria> => {
    const response = await apiClient.get<ResumenTesoreria>('/tesoreria/resumen', { params });
    return response.data;
  },

  // Desglose de saldo
  obtenerDesgloseSaldo: async (params?: { consolidar_todas?: boolean }): Promise<DesgloseSaldo> => {
    const response = await apiClient.get<DesgloseSaldo>('/tesoreria/desglose-saldo', { params });
    return response.data;
  },

  obtenerDesgloseEfectivo: async (
    params?: { consolidar_todas?: boolean }
  ): Promise<DesgloseEfectivoTesoreriaResponse> => {
    const response = await apiClient.get<DesgloseEfectivoTesoreriaResponse>(
      '/tesoreria/desglose-efectivo',
      { params }
    );
    return response.data;
  },

  // Configuración
  obtenerConfiguracion: async (): Promise<ConfiguracionTesoreria> => {
    const response = await apiClient.get<ConfiguracionTesoreria>('/tesoreria/configuracion');
    return response.data;
  },

  actualizarConfiguracion: async (data: Partial<ConfiguracionTesoreria>): Promise<ConfiguracionTesoreria> => {
    const response = await apiClient.put<ConfiguracionTesoreria>('/tesoreria/configuracion', data);
    return response.data;
  },

  // Categorías
  obtenerCategorias: async (): Promise<CategoriasResponse> => {
    const response = await apiClient.get<CategoriasResponse>('/tesoreria/categorias');
    return response.data;
  },

  obtenerResumenRecaudo: async (params?: {
    fecha?: string;
    fecha_desde?: string;
    fecha_hasta?: string;
    consolidar_todas?: boolean;
  }): Promise<RecaudoResumen> => {
    const response = await apiClient.get<RecaudoResumen>('/tesoreria/recaudo/resumen', { params });
    return response.data;
  },

  listarMovimientosRecaudo: async (params?: {
    fecha?: string;
    fecha_desde?: string;
    fecha_hasta?: string;
    consolidar_todas?: boolean;
  }): Promise<RecaudoMovimiento[]> => {
    const response = await apiClient.get<RecaudoMovimiento[]>('/tesoreria/recaudo/movimientos', { params });
    return response.data;
  },

  actualizarCuentaPrincipal: async (nombre: string): Promise<{ cuenta_principal_nombre: string }> => {
    const response = await apiClient.put<{ cuenta_principal_nombre: string }>(
      '/tesoreria/recaudo/cuenta-principal',
      { nombre },
    );
    return response.data;
  },

  barrerRecaudo: async (data: {
    origen_destino: 'nequi' | 'daviplata';
    monto: number;
    numero_comprobante?: string;
    concepto?: string;
  }): Promise<RecaudoMovimiento[]> => {
    const response = await apiClient.post<RecaudoMovimiento[]>('/tesoreria/recaudo/barrido', data);
    return response.data;
  },

  conciliarDatafono: async (data: {
    fecha: string;
    neto_extracto: number;
    concepto?: string;
  }): Promise<RecaudoMovimiento> => {
    const response = await apiClient.post<RecaudoMovimiento>('/tesoreria/recaudo/conciliar-datafono', data);
    return response.data;
  },

  anularMovimientoRecaudo: async (
    movimientoId: string,
    motivo?: string,
  ): Promise<RecaudoMovimiento[]> => {
    const response = await apiClient.post<RecaudoMovimiento[]>(
      `/tesoreria/recaudo/movimientos/${movimientoId}/anular`,
      { motivo },
    );
    return response.data;
  },

  // Comprobantes
  /** Obtiene el PDF sin disparar descarga (p. ej. vista previa en modal). */
  obtenerComprobanteEgresoPdf: fetchComprobanteEgresoPdf,

  descargarComprobanteEgreso: async (
    movimientoId: string,
    opts?: { consolidarTodas?: boolean; sucursalId?: string },
  ): Promise<void> => {
    const { blob, filename } = await fetchComprobanteEgresoPdf(movimientoId, opts);
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  /** Adjunta factura de compra (PDF/imagen) al egreso ya registrado. */
  adjuntarFacturaSoporte: async (
    movimientoId: string,
    file: File,
    numeroFactura?: string,
  ): Promise<MovimientoTesoreria> => {
    const form = new FormData();
    form.append('file', file);
    if (numeroFactura?.trim()) form.append('numero_factura', numeroFactura.trim());
    const response = await apiClient.post<MovimientoTesoreria>(
      `/tesoreria/movimientos/${movimientoId}/factura-soporte`,
      form,
      { headers: { 'Content-Type': 'multipart/form-data' } },
    );
    return response.data;
  },
};
