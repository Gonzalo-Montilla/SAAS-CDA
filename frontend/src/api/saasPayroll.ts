import { apiClient } from './client';

export type PayrollMode = 'manual' | 'test' | 'production';

export type SaasPayrollTenantRow = {
  tenant_id: string;
  slug: string;
  nombre: string;
  nomina_enabled: boolean;
  payroll_mode: PayrollMode;
  payroll_quota: number;
  payroll_used: number;
  payroll_remaining: number;
};

export type SaasPayrollPool = {
  total_documents: number;
  expires_on: string | null;
  assigned: number;
  used: number;
  available: number;
  remaining_in_pool: number;
  by_tenant?: SaasPayrollTenantRow[];
};

export type SaasTenantPayroll = {
  nomina_enabled: boolean;
  payroll_mode: PayrollMode;
  payroll_quota: number;
  payroll_used: number;
  payroll_remaining: number;
  nit_cda: string | null;
  pool: SaasPayrollPool;
};

export const saasPayrollApi = {
  getPool: async () => {
    const { data } = await apiClient.get<SaasPayrollPool>('/saas/auth/payroll-pool');
    return data;
  },
  patchPool: async (body: { total_documents?: number; expires_on?: string | null }) => {
    const { data } = await apiClient.patch<SaasPayrollPool>('/saas/auth/payroll-pool', body);
    return data;
  },
  getTenant: async (tenantId: string) => {
    const { data } = await apiClient.get<SaasTenantPayroll>(`/saas/auth/tenants/${tenantId}/payroll`);
    return data;
  },
  patchTenant: async (
    tenantId: string,
    body: { nomina_enabled?: boolean; payroll_mode?: PayrollMode; payroll_quota?: number },
  ) => {
    const { data } = await apiClient.patch<SaasTenantPayroll>(`/saas/auth/tenants/${tenantId}/payroll`, body);
    return data;
  },
};
