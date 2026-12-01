import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FileText, Loader2, Save } from 'lucide-react';
import { saasPayrollApi, type PayrollMode } from '../api/saasPayroll';
import { extractApiErrorMessage } from '../utils/apiError';

const MODE_LABEL: Record<PayrollMode, string> = {
  manual: 'Manual',
  test: 'Habilitación',
  production: 'Producción',
};

function modeClass(mode: PayrollMode): string {
  if (mode === 'production') return 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200';
  if (mode === 'test') return 'bg-amber-50 text-amber-800 ring-1 ring-amber-200';
  return 'bg-slate-100 text-slate-700 ring-1 ring-slate-200';
}

export default function SaasNominaMetricasPanel() {
  const queryClient = useQueryClient();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['saas-payroll-pool'],
    queryFn: () => saasPayrollApi.getPool(),
  });

  const [poolTotal, setPoolTotal] = useState('5000');
  const [expiresOn, setExpiresOn] = useState('');
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  useEffect(() => {
    if (!data) return;
    setPoolTotal(String(data.total_documents ?? 0));
    setExpiresOn(data.expires_on ? String(data.expires_on).slice(0, 10) : '');
  }, [data]);

  const savePool = useMutation({
    mutationFn: () =>
      saasPayrollApi.patchPool({
        total_documents: Number(poolTotal) || 0,
        expires_on: expiresOn || null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['saas-payroll-pool'] });
      setFeedback({ type: 'success', message: 'Bolsa de CDASoft actualizada.' });
    },
    onError: (err) => setFeedback({ type: 'error', message: extractApiErrorMessage(err, 'No se pudo guardar la bolsa.') }),
  });

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Loader2 className="h-4 w-4 animate-spin" /> Cargando bolsa de nómina...
      </div>
    );
  }
  if (isError || !data) {
    return (
      <p className="text-sm text-rose-700">{extractApiErrorMessage(error, 'No se pudo cargar la bolsa de e-Misión.')}</p>
    );
  }

  const rows = data.by_tenant ?? [];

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

      <p className="text-sm text-slate-600">
        CDASoft compra el plan a e-Misión (hoy, 5.000 documentos). De esa bolsa se reparte cupo a cada CDA. Las
        pruebas de habilitación no restan. Producción resta un documento por 102 aceptado al enviar.
      </p>

      <div className="section-card p-5">
        <div className="mb-4 flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
            <FileText className="h-5 w-5" />
          </div>
          <div>
            <p className="text-base font-semibold text-slate-900">Plan comprado a e-Misión</p>
            <p className="text-sm text-slate-500">El cupo de cada CDA se cambia en su perfil, no aquí.</p>
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="text-sm">
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
              Documentos del plan
            </span>
            <input
              className="input-corporate"
              type="number"
              min={0}
              value={poolTotal}
              onChange={(e) => setPoolTotal(e.target.value)}
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-500">Vence</span>
            <input
              className="input-corporate"
              type="date"
              value={expiresOn}
              onChange={(e) => setExpiresOn(e.target.value)}
            />
          </label>
          <div className="flex items-end">
            <button
              type="button"
              className="btn-corporate-primary inline-flex items-center gap-2 px-4"
              disabled={savePool.isLoading}
              onClick={() => savePool.mutate()}
            >
              {savePool.isLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              Guardar plan
            </button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
        <div className="kpi-card">
          <p className="kpi-label">Plan</p>
          <p className="kpi-value">{data.total_documents}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Asignados a CDA</p>
          <p className="kpi-value">{data.assigned}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Libres para asignar</p>
          <p className="kpi-value">{data.available}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Usados (producción)</p>
          <p className="kpi-value">{data.used}</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Quedan en el plan</p>
          <p className="kpi-value">{data.remaining_in_pool}</p>
        </div>
      </div>

      <div className="section-card p-5">
        <p className="text-base font-semibold text-slate-900">Reparto por CDA</p>
        <p className="mb-4 text-sm text-slate-500">
          El cupo de cada CDA se cambia en su perfil (Nómina electrónica). Aquí se ve el consumo contra el plan de
          5.000.
        </p>
        {rows.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center text-sm text-slate-500">
            Ningún CDA tiene nómina encendida ni cupo asignado.
          </p>
        ) : (
          <div className="table-shell">
            <table className="table-enterprise">
              <thead>
                <tr>
                  <th>CDA</th>
                  <th>Ambiente</th>
                  <th className="table-enterprise-col-monto">Cupo</th>
                  <th className="table-enterprise-col-monto">Usados</th>
                  <th className="table-enterprise-col-monto">Quedan</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.tenant_id}>
                    <td>
                      <p className="font-semibold text-slate-900">{row.nombre}</p>
                      <p className="text-xs text-slate-500">/{row.slug}</p>
                    </td>
                    <td>
                      <span
                        className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${modeClass(row.payroll_mode)}`}
                      >
                        {MODE_LABEL[row.payroll_mode] || row.payroll_mode}
                      </span>
                    </td>
                    <td className="table-enterprise-col-monto">{row.payroll_quota}</td>
                    <td className="table-enterprise-col-monto">{row.payroll_used}</td>
                    <td className="table-enterprise-col-monto">{row.payroll_remaining}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
