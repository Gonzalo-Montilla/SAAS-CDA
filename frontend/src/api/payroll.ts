import { apiClient } from './client';

export type PayrollEmployee = {
  id: string;
  document_type: 'CC' | 'CE' | 'PPT';
  document_number: string;
  first_name: string;
  other_names?: string | null;
  first_surname: string;
  second_surname?: string | null;
  cargo?: string | null;
  contract_type: 'indefinido' | 'fijo' | 'obra' | 'aprendizaje' | 'practicas';
  entry_date: string;
  exit_date?: string | null;
  salary: number;
  integral_salary: boolean;
  pay_period: 'mes' | 'quincena';
  payment_method: 'efectivo' | 'consignacion';
  bank_name?: string | null;
  account_type?: 'ahorros' | 'corriente' | null;
  account_number?: string | null;
  eps?: string | null;
  pension_fund?: string | null;
  arl?: string | null;
  compensation_fund?: string | null;
  risk_class: number;
  phone?: string | null;
  address?: string | null;
  emergency_name?: string | null;
  emergency_relation?: string | null;
  emergency_phone?: string | null;
  email?: string | null;
};

export type PayrollEmployeeIn = Omit<PayrollEmployee, 'id'>;

export type PayrollSlip = {
  id: string;
  employee_id: string;
  employee_name: string;
  document_number: string;
  document_type?: string;
  cargo?: string | null;
  salary: number;
  integral_salary: boolean;
  pay_period: 'mes' | 'quincena';
  days_worked: number;
  days_touched: boolean;
  extra_diurna: number;
  extra_nocturna: number;
  extra_domingo: number;
  incapacity_days: number;
  loan: number;
  libranza: number;
  sueldo: number;
  auxilio: number;
  extra_diurna_pago: number;
  extra_nocturna_pago: number;
  extra_domingo_pago: number;
  incapacidad: number;
  salud: number;
  pension: number;
  solidaridad: number;
  solidaridad_pct?: number;
  hora_ordinaria: number;
  devengado: number;
  deducido: number;
  neto: number;
  primera_quincena: number;
  segunda_quincena: number;
  ibc: number;
  pila_pension: number;
  pila_arl: number;
  pila_caja: number;
  pila_salud: number;
  pila_sena: number;
  pila_icbf: number;
  pila_total: number;
  prima_causada: number;
  cesantias_causadas: number;
  intereses_causados: number;
  vacaciones_causadas: number;
  vacaciones_dias: number;
  prima_pagada?: number;
  cesantias_pagadas?: number;
  intereses_pagados?: number;
  vacaciones_pagadas?: number;
  vacaciones_pagadas_dias?: number | null;
  status: string;
  pending_adjust: boolean;
  adjust_kind?: string | null;
  cune?: string | null;
  dian_note?: string | null;
  emision_id?: string | null;
  sequence_code?: string | null;
  issued_ambiente?: number | null;
  cune_qr_url?: string | null;
  cune_qr_svg?: string | null;
};

export type PayrollRun = {
  id: string;
  year: number;
  month: number;
  status: 'abierta' | 'cerrada';
  payroll_mode: 'manual' | 'test' | 'production';
  payroll_quota?: number;
  payroll_used?: number;
  payroll_remaining?: number;
  can_send_dian?: boolean;
  tenant_name?: string;
  tenant_nit?: string | null;
  slips: PayrollSlip[];
  pila_amount: number;
  pila_pension: number;
  pila_arl: number;
  pila_caja: number;
  pila_salud: number;
  pila_sena: number;
  pila_icbf: number;
  exonerado_parafiscales: boolean;
  people_count: number;
  neto_total: number;
  devengado_total: number;
  deducido_total: number;
  primera_total: number;
  segunda_total: number;
  prima_amount: number;
  cesantias_amount: number;
  intereses_amount: number;
  vacaciones_amount: number;
  vacaciones_days: number;
  smmlv?: number;
  auxilio_transporte?: number;
  hours_in_month?: number;
  sunday_factor?: number | string;
  paid_at?: string | null;
  paid_from?: string | null;
  first_paid_at?: string | null;
  first_paid_from?: string | null;
  second_paid_at?: string | null;
  second_paid_from?: string | null;
  pila_paid_at?: string | null;
  pila_paid_from?: string | null;
  prima_pagada?: boolean;
  cesantias_pagadas?: boolean;
  intereses_pagados?: boolean;
  prima_a_pagar?: number;
  cesantias_a_pagar?: number;
  intereses_a_pagar?: number;
  cesantias_anio?: number | null;
  intereses_anio?: number | null;
};

export type PayrollPayKind = 'mes' | 'primera' | 'segunda' | 'pila' | 'prima' | 'cesantias' | 'intereses' | 'vacaciones';
export type PayrollPayFrom = 'cuenta_principal' | 'nequi' | 'daviplata';

export type PayrollPayIn = {
  kind: PayrollPayKind;
  paid_from: PayrollPayFrom;
  employee_id?: string;
  vacaciones_days?: number;
  vacaciones_start?: string;
  vacaciones_end?: string;
};

export type PayrollCedulaLookup = {
  encontrado: boolean;
  document_number?: string | null;
  first_name?: string | null;
  other_names?: string | null;
  first_surname?: string | null;
  second_surname?: string | null;
  full_name?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  cached?: boolean;
};

export type PayrollSlipPatch = {
  days_worked?: number;
  extra_diurna?: number;
  extra_nocturna?: number;
  extra_domingo?: number;
  incapacity_days?: number;
  loan?: number;
  libranza?: number;
};

export const payrollApi = {
  listEmployees: async (q?: string) => {
    const { data } = await apiClient.get<PayrollEmployee[]>('/payroll/employees', { params: q ? { q } : {} });
    return data;
  },
  lookupCedula: async (documentNumber: string) => {
    const { data } = await apiClient.get<PayrollCedulaLookup>('/payroll/employees/lookup-cedula', {
      params: { document_number: documentNumber },
    });
    return data;
  },
  createEmployee: async (payload: PayrollEmployeeIn) => {
    const { data } = await apiClient.post<PayrollEmployee>('/payroll/employees', payload);
    return data;
  },
  updateEmployee: async (id: string, payload: PayrollEmployeeIn) => {
    const { data } = await apiClient.put<PayrollEmployee>(`/payroll/employees/${id}`, payload);
    return data;
  },
  currentRun: async (year: number, month: number) => {
    const { data } = await apiClient.get<PayrollRun>('/payroll/runs/current', { params: { year, month } });
    return data;
  },
  patchSlip: async (runId: string, slipId: string, payload: PayrollSlipPatch) => {
    const { data } = await apiClient.patch<PayrollRun>(`/payroll/runs/${runId}/slips/${slipId}`, payload);
    return data;
  },
  closeRun: async (runId: string) => {
    const { data } = await apiClient.post<PayrollRun>(`/payroll/runs/${runId}/close`);
    return data;
  },
  reopenRun: async (runId: string) => {
    const { data } = await apiClient.post<PayrollRun>(`/payroll/runs/${runId}/reopen`);
    return data;
  },
  payRun: async (runId: string, payload: PayrollPayIn) => {
    const { data } = await apiClient.post<PayrollRun>(`/payroll/runs/${runId}/pay`, payload);
    return data;
  },
  sendSlip: async (runId: string, slipId: string) => {
    const { data } = await apiClient.post<PayrollRun>(`/payroll/runs/${runId}/slips/${slipId}/send`);
    return data;
  },
  adjustSlip: async (runId: string, slipId: string, kind: 'reemplazar' | 'eliminar') => {
    const { data } = await apiClient.post<PayrollRun>(`/payroll/runs/${runId}/slips/${slipId}/adjust`, { kind });
    return data;
  },
  sendRun: async (runId: string) => {
    const { data } = await apiClient.post<PayrollRun>(`/payroll/runs/${runId}/send`);
    return data;
  },
  downloadSlipPdf: async (runId: string, slipId: string, filename: string) => {
    const { data } = await apiClient.get<Blob>(`/payroll/runs/${runId}/slips/${slipId}/pdf`, {
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(data);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    window.URL.revokeObjectURL(url);
  },
};
