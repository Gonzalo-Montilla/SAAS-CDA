import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, Save } from 'lucide-react';
import { saasPayrollApi, type PayrollMode } from '../api/saasPayroll';
import { extractApiErrorMessage } from '../utils/apiError';

interface Props {
  tenantId: string;
}

const MODE_HELP: Record<PayrollMode, string> = {
  manual: 'El CDA liquida e imprime. No envía nada a la DIAN.',
  test: 'El CDA envía el 102 a habilitación. No gasta documentos del plan.',
  production: 'El CDA envía el 102 real. Cada envío resta un documento de su cupo.',
};

export default function SaasTenantNominaPanel({ tenantId }: Props) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['saas-payroll', tenantId],
    queryFn: () => saasPayrollApi.getTenant(tenantId),
  });

  const [mode, setMode] = useState<PayrollMode>('manual');
  const [quota, setQuota] = useState('0');
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  useEffect(() => {
    if (!data) return;
    setMode(data.payroll_mode);
    setQuota(String(data.payroll_quota ?? 0));
  }, [data]);

  const saveTenant = useMutation({
    mutationFn: () =>
      saasPayrollApi.patchTenant(tenantId, {
        payroll_mode: mode,
        payroll_quota: Number(quota) || 0,
      }),
    onSuccess: async (next) => {
      await queryClient.invalidateQueries({ queryKey: ['saas-payroll', tenantId] });
      await queryClient.invalidateQueries({ queryKey: ['saas-payroll-pool'] });
      setFeedback({
        type: 'success',
        message:
          next.payroll_mode === 'manual'
            ? 'Guardado. El CDA no envía a la DIAN.'
            : next.payroll_mode === 'test'
              ? 'Guardado. Habilitación: no gasta el plan de CDASoft.'
              : `Guardado. Cupo de este CDA: ${next.payroll_quota} documentos.`,
      });
    },
    onError: (err) => setFeedback({ type: 'error', message: extractApiErrorMessage(err, 'No se pudo guardar el CDA.') }),
  });

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Loader2 className="h-4 w-4 animate-spin" /> Cargando nómina electrónica...
      </div>
    );
  }
  if (isError || !data) {
    return (
      <p className="text-sm text-rose-700">{extractApiErrorMessage(error, 'No se pudo cargar la nómina electrónica.')}</p>
    );
  }

  const availableForThis = data.pool.available + data.payroll_quota;

  return (
    <div className="space-y-5">
      {feedback && (
        <p
          className={`rounded-xl border px-4 py-3 text-sm ${
            feedback.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : 'border-rose-200 bg-rose-50 text-rose-800'
          }`}
        >
          {feedback.message}
        </p>
      )}

      {!data.nomina_enabled && (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          El módulo Nómina de este CDA está apagado. Enciéndalo en los datos del CDA para que el gerente lo vea.
        </p>
      )}

      <p className="text-sm text-slate-500">
        El plan de e-Misión (5.000 documentos) se administra en el módulo de métricas, no aquí. Aquí solo se reparte
        cupo de esa bolsa a este CDA.
      </p>

      <div className="section-card space-y-4 p-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-500">Ambiente</span>
            <select className="input-corporate" value={mode} onChange={(e) => setMode(e.target.value as PayrollMode)}>
              <option value="manual">Manual — solo liquidar e imprimir</option>
              <option value="test">Habilitación DIAN (no gasta plan)</option>
              <option value="production">Producción DIAN (gasta cupo)</option>
            </select>
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
              Documentos asignados
            </span>
            <input
              className="input-corporate"
              type="number"
              min={0}
              max={availableForThis}
              value={quota}
              onChange={(e) => setQuota(e.target.value)}
            />
          </label>
        </div>
        <p className="text-xs text-slate-500">{MODE_HELP[mode]}</p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="kpi-card">
          <p className="kpi-label">Cupo</p>
          <p className="kpi-value text-2xl">{data.payroll_quota}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Usados</p>
          <p className="kpi-value text-2xl">{data.payroll_used}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Quedan</p>
          <p className="kpi-value text-2xl">{data.payroll_remaining}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Libres en el plan</p>
          <p className="kpi-value text-2xl">{data.pool.available}</p>
        </div>
      </div>
      {mode === 'production' && !data.nit_cda && (
        <p className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          Falta el NIT del CDA. Sin NIT no se puede pasar a producción.
        </p>
      )}
      <p className="text-xs text-slate-500">
        Puede asignar hasta {availableForThis}. Un documento = un 102 del mes por trabajador. Las quincenas no se
        envían.
      </p>
      <button
        type="button"
        className="btn-corporate-primary inline-flex items-center gap-2"
        disabled={saveTenant.isLoading}
        onClick={() => saveTenant.mutate()}
      >
        {saveTenant.isLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
        Guardar este CDA
      </button>
    </div>
  );
}
