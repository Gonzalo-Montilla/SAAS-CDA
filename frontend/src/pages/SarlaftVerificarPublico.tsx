import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { sarlaftApi } from '../api/sarlaft';

export default function SarlaftVerificarPublico() {
  const { tenantSlug = '', certificateCode = '' } = useParams();
  const query = useQuery({
    queryKey: ['sarlaft-verify-public', tenantSlug, certificateCode],
    queryFn: () => sarlaftApi.verifyCertificatePublic(tenantSlug, certificateCode),
    enabled: Boolean(tenantSlug && certificateCode),
    retry: false,
  });

  const data = query.data;
  const ok = Boolean(data?.valido);

  return (
    <div className="corporate-shell min-h-screen py-10 px-4">
      <div className="mx-auto max-w-2xl section-card p-6 md:p-8">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">CDASOFT · SARLAFT</p>
        <h1 className="mt-1 text-xl font-bold text-slate-900">Verificación de certificado</h1>
        {query.isLoading && <p className="mt-4 text-sm text-slate-600">Consultando el código...</p>}
        {query.isError && (
          <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
            No fue posible verificar este certificado. Revise el enlace o el código.
          </p>
        )}
        {data && (
          <>
            <span
              className={`mt-4 inline-flex rounded-full px-3 py-1 text-xs font-semibold ${
                ok
                  ? 'border border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border border-rose-200 bg-rose-50 text-rose-800'
              }`}
            >
              {ok ? 'Certificado verificado' : 'No es posible verificar este certificado'}
            </span>
            <dl className="mt-4 grid grid-cols-1 gap-2 text-sm md:grid-cols-[160px_1fr]">
              <dt className="text-slate-500">Organización</dt>
              <dd className="font-medium text-slate-900">{data.tenant_slug || '—'}</dd>
              <dt className="text-slate-500">Código</dt>
              <dd className="break-all font-mono text-xs text-slate-800">{data.certificate_code}</dd>
              {ok && (
                <>
                  <dt className="text-slate-500">Sujeto</dt>
                  <dd className="font-medium text-slate-900">{data.full_name || '—'}</dd>
                  <dt className="text-slate-500">Documento</dt>
                  <dd className="text-slate-800">
                    {(data.doc_type || '')} {data.doc_number || ''}
                  </dd>
                  <dt className="text-slate-500">Resultado</dt>
                  <dd className="font-semibold text-slate-900">{data.result_label || data.risk_level || '—'}</dd>
                  {data.generated_at && (
                    <>
                      <dt className="text-slate-500">Emitido</dt>
                      <dd className="text-slate-800">{new Date(data.generated_at).toLocaleString('es-CO')}</dd>
                    </>
                  )}
                </>
              )}
            </dl>
            {data.detail && !ok && <p className="mt-3 text-sm text-slate-600">{data.detail}</p>}
          </>
        )}
      </div>
    </div>
  );
}
