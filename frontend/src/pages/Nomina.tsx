import { useMemo, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Banknote,
  Building2,
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Landmark,
  Plus,
  Printer,
  Search,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import Layout from '../components/Layout';
import { useBrand } from '../contexts/BrandContext';
import { useToast } from '../contexts/ToastContext';
import {
  payrollApi,
  type PayrollEmployee,
  type PayrollEmployeeIn,
  type PayrollPayFrom,
  type PayrollPayKind,
  type PayrollRun,
  type PayrollSlip,
  type PayrollSlipPatch,
} from '../api/payroll';
import { tesoreriaApi } from '../api/tesoreria';
import { extractApiErrorMessage } from '../utils/apiError';

const MONTHS = [
  'Enero',
  'Febrero',
  'Marzo',
  'Abril',
  'Mayo',
  'Junio',
  'Julio',
  'Agosto',
  'Septiembre',
  'Octubre',
  'Noviembre',
  'Diciembre',
];

const STATUS_LABEL: Record<string, string> = {
  por_revisar: 'Por revisar',
  comprobante: 'Comprobante',
  lista: 'Lista para enviar',
  enviada: 'Enviada',
  aceptada: 'Autorizada',
  devuelta: 'Devuelta',
  anulada: 'Anulada',
};

const CONTRACT_LABEL: Record<PayrollEmployeeIn['contract_type'], string> = {
  indefinido: 'Término indefinido',
  fijo: 'Término fijo',
  obra: 'Obra o labor',
  aprendizaje: 'Aprendizaje',
  practicas: 'Prácticas',
};

const RISK_LABEL: Record<number, string> = {
  1: 'I — riesgo mínimo',
  2: 'II — riesgo bajo',
  3: 'III — riesgo medio',
  4: 'IV — riesgo alto',
  5: 'V — riesgo máximo',
};

type PayslipKind = 'primera' | 'segunda' | 'mes';
type SlipDraft = {
  days_worked: number;
  extra_diurna: number;
  extra_nocturna: number;
  extra_domingo: number;
  incapacity_days: number;
  loan: number;
  libranza: number;
};

function money(v: number): string {
  return new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 }).format(v);
}

function daysLabel(v: number): string {
  return new Intl.NumberFormat('es-CO', { maximumFractionDigits: 1 }).format(Number(v) || 0);
}

function employeeFullName(emp: PayrollEmployee): string {
  return [emp.first_name, emp.other_names, emp.first_surname, emp.second_surname].filter(Boolean).join(' ');
}

function draftFromSlip(slip: PayrollSlip): SlipDraft {
  return {
    days_worked: Number(slip.days_worked),
    extra_diurna: Number(slip.extra_diurna),
    extra_nocturna: Number(slip.extra_nocturna),
    extra_domingo: Number(slip.extra_domingo),
    incapacity_days: Number(slip.incapacity_days),
    loan: Number(slip.loan),
    libranza: Number(slip.libranza),
  };
}

function emptyEmployee(): PayrollEmployeeIn {
  return {
    document_type: 'CC',
    document_number: '',
    first_name: '',
    other_names: '',
    first_surname: '',
    second_surname: '',
    cargo: '',
    contract_type: 'indefinido',
    entry_date: '',
    exit_date: '',
    salary: 0,
    integral_salary: false,
    pay_period: 'mes',
    payment_method: 'efectivo',
    bank_name: '',
    account_type: 'ahorros',
    account_number: '',
    eps: '',
    pension_fund: '',
    arl: '',
    compensation_fund: '',
    risk_class: 1,
    phone: '',
    address: '',
    emergency_name: '',
    emergency_relation: '',
    emergency_phone: '',
    email: '',
  };
}

function employeeToForm(emp: PayrollEmployee): PayrollEmployeeIn {
  return {
    ...emptyEmployee(),
    ...emp,
    other_names: emp.other_names || '',
    second_surname: emp.second_surname || '',
    cargo: emp.cargo || '',
    exit_date: emp.exit_date || '',
    bank_name: emp.bank_name || '',
    account_number: emp.account_number || '',
    eps: emp.eps || '',
    pension_fund: emp.pension_fund || '',
    arl: emp.arl || '',
    compensation_fund: emp.compensation_fund || '',
    phone: emp.phone || '',
    address: emp.address || '',
    emergency_name: emp.emergency_name || '',
    emergency_relation: emp.emergency_relation || '',
    emergency_phone: emp.emergency_phone || '',
    email: emp.email || '',
  };
}

function cleanPayload(form: PayrollEmployeeIn): PayrollEmployeeIn {
  const blank = (v?: string | null) => (v && v.trim() ? v.trim() : null);
  return {
    ...form,
    document_number: form.document_number.trim(),
    other_names: blank(form.other_names),
    second_surname: blank(form.second_surname),
    cargo: blank(form.cargo),
    exit_date: blank(form.exit_date),
    bank_name: form.payment_method === 'consignacion' ? blank(form.bank_name) : null,
    account_type: form.payment_method === 'consignacion' ? form.account_type : null,
    account_number: form.payment_method === 'consignacion' ? blank(form.account_number) : null,
    eps: blank(form.eps),
    pension_fund: blank(form.pension_fund),
    arl: blank(form.arl),
    compensation_fund: blank(form.compensation_fund),
    phone: blank(form.phone),
    address: blank(form.address),
    emergency_name: blank(form.emergency_name),
    emergency_relation: blank(form.emergency_relation),
    emergency_phone: blank(form.emergency_phone),
    email: blank(form.email),
  };
}

function Field({ label, children, className = '' }: { label: string; children: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-500">{label}</span>
      {children}
    </label>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '—';
  const first = parts[0][0] || '';
  const last = parts.length > 1 ? parts[parts.length - 1][0] || '' : '';
  return `${first}${last}`.toUpperCase();
}

function Avatar({ name, className = '' }: { name: string; className?: string }) {
  return (
    <div
      className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-sm font-bold text-brand-700 ${className}`}
    >
      {initials(name)}
    </div>
  );
}

function FichaSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-4 sm:p-5">
      <h3 className="mb-4 text-sm font-semibold text-slate-900">{title}</h3>
      <div className="grid gap-3 sm:grid-cols-2">{children}</div>
    </section>
  );
}

function Stat({ label, value, icon: Icon }: { label: string; value: string; icon?: LucideIcon }) {
  return (
    <div className="kpi-card">
      <p className="kpi-label flex items-center gap-1.5">
        {Icon ? <Icon className="h-3.5 w-3.5 text-primary-600" /> : null}
        {label}
      </p>
      <p className="kpi-value mt-2 break-words text-2xl tabular-nums sm:text-3xl">{value}</p>
    </div>
  );
}

function MoneyRow({ label, value, hideZero }: { label: string; value: number; hideZero?: boolean }) {
  if (hideZero && !value) return null;
  return (
    <div className="flex items-baseline justify-between gap-4 py-1">
      <span className="text-sm text-slate-600">{label}</span>
      <span className="tabular-nums text-sm font-semibold text-slate-900">{money(value)}</span>
    </div>
  );
}

function AmountPanel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200/80 bg-slate-50/80 p-4">
      <p className="kpi-label mb-3">{title}</p>
      {children}
    </div>
  );
}

function recaudoName(id: PayrollPayFrom, nombreCuenta?: string | null): string {
  if (id === 'nequi') return 'Nequi';
  if (id === 'daviplata') return 'Daviplata';
  return (nombreCuenta || '').trim() || 'Cuenta principal';
}

function statusClass(status: string): string {
  if (status === 'aceptada') return 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200';
  if (status === 'por_revisar') return 'bg-brand-50 text-brand-800 ring-1 ring-brand-200';
  if (status === 'comprobante') return 'bg-slate-100 text-slate-700 ring-1 ring-slate-200';
  if (status === 'devuelta' || status === 'anulada') return 'bg-rose-50 text-rose-800 ring-1 ring-rose-200';
  return 'bg-amber-50 text-amber-800 ring-1 ring-amber-200';
}

function statusBarClass(status: string): string {
  if (status === 'aceptada') return 'border-l-emerald-500';
  if (status === 'devuelta' || status === 'anulada') return 'border-l-rose-500';
  if (status === 'enviada' || status === 'lista') return 'border-l-amber-500';
  if (status === 'por_revisar') return 'border-l-brand-500';
  return 'border-l-slate-300';
}

function payslipLines(slip: PayrollSlip, kind: PayslipKind) {
  const sueldoMitad = Math.round(slip.sueldo / 2);
  const auxilioMitad = Math.round(slip.auxilio / 2);
  if (kind === 'primera') {
    return {
      title: 'Primera quincena',
      earned: [
        { label: 'Sueldo (mitad)', value: sueldoMitad },
        { label: 'Auxilio de transporte (mitad)', value: auxilioMitad },
      ],
      deducted: [] as { label: string; value: number }[],
      totalEarned: slip.primera_quincena,
      totalDeducted: 0,
      neto: slip.primera_quincena,
      note: 'Mitad del sueldo y del auxilio. Los descuentos van en la segunda.',
    };
  }
  if (kind === 'segunda') {
    const earned = [
      { label: 'Sueldo (resto)', value: slip.sueldo - sueldoMitad },
      { label: 'Auxilio de transporte (resto)', value: slip.auxilio - auxilioMitad },
      { label: 'Hora extra diurna', value: slip.extra_diurna_pago },
      { label: 'Hora extra nocturna', value: slip.extra_nocturna_pago },
      { label: 'Domingo o festivo', value: slip.extra_domingo_pago },
      { label: 'Incapacidad (empresa)', value: slip.incapacidad },
    ];
    const deducted = [
      { label: 'Salud 4%', value: slip.salud },
      { label: 'Pensión 4%', value: slip.pension },
      { label: 'Fondo de solidaridad', value: slip.solidaridad },
      { label: 'Préstamo', value: slip.loan },
      { label: 'Libranza', value: slip.libranza },
    ];
    return {
      title: 'Segunda quincena',
      earned,
      deducted,
      totalEarned: earned.reduce((s, r) => s + r.value, 0),
      totalDeducted: deducted.reduce((s, r) => s + r.value, 0),
      neto: slip.segunda_quincena,
      note: 'Aquí van extras, incapacidad y todos los descuentos.',
    };
  }
  const earned = [
    { label: 'Sueldo del periodo', value: slip.sueldo },
    { label: 'Auxilio de transporte', value: slip.auxilio },
    { label: 'Hora extra diurna', value: slip.extra_diurna_pago },
    { label: 'Hora extra nocturna', value: slip.extra_nocturna_pago },
    { label: 'Domingo o festivo', value: slip.extra_domingo_pago },
    { label: 'Incapacidad (empresa)', value: slip.incapacidad },
  ];
  const deducted = [
    { label: 'Salud 4%', value: slip.salud },
    { label: 'Pensión 4%', value: slip.pension },
    { label: 'Fondo de solidaridad', value: slip.solidaridad },
    { label: 'Préstamo', value: slip.loan },
    { label: 'Libranza', value: slip.libranza },
  ];
  return {
    title: 'Mes completo',
    earned,
    deducted,
    totalEarned: slip.devengado,
    totalDeducted: slip.deducido,
    neto: slip.neto,
    note: 'Este es el documento del mes. Si hay envío a la DIAN, se manda este, no las quincenas.',
  };
}

function PayslipModal({
  run,
  slip,
  kind,
  logoSrc,
  onKind,
  onClose,
}: {
  run: PayrollRun;
  slip: PayrollSlip;
  kind: PayslipKind;
  logoSrc: string;
  onKind: (k: PayslipKind) => void;
  onClose: () => void;
}) {
  const monthName = MONTHS[run.month - 1] || '';
  const lines = payslipLines(slip, kind);
  const periodLabel = `${lines.title} · ${monthName} ${run.year}`;
  const quincena = slip.pay_period === 'quincena';

  const printSlip = () => {
    const earnedRows = lines.earned
      .filter((r) => r.value)
      .map((r) => `<tr><td>${r.label}</td><td>${money(r.value)}</td></tr>`)
      .join('');
    const deductedRows = lines.deducted
      .filter((r) => r.value)
      .map((r) => `<tr><td>${r.label}</td><td>${money(r.value)}</td></tr>`)
      .join('');
    const logoAbs =
      logoSrc.startsWith('http') || logoSrc.startsWith('data:')
        ? logoSrc
        : `${window.location.origin}${logoSrc.startsWith('/') ? '' : '/'}${logoSrc}`;
    const html = `<!doctype html><html><head><meta charset="utf-8"><title>Desprendible</title>
      <style>
        @page { margin: 12mm; }
        * { box-sizing: border-box; }
        body { font-family: Inter, Segoe UI, sans-serif; color: #0f172a; margin: 0; background: #fff; }
        .sheet { max-width: 740px; margin: 0 auto; }
        .band { background: #0a1d3d; color: #fff; padding: 18px 22px; border-radius: 14px; display: flex; gap: 14px; align-items: center; }
        .band img { height: 42px; width: auto; background: #fff; border-radius: 8px; padding: 4px; }
        .band h1 { margin: 0; font-size: 18px; }
        .band p { margin: 4px 0 0; font-size: 12px; color: #c5cae9; }
        .who { margin: 16px 0; padding: 14px 16px; background: #f8fafc; border: 1px solid #d9e2ef; border-radius: 12px; display: grid; grid-template-columns: 1fr 1fr; gap: 8px 16px; font-size: 13px; }
        .who b { display: block; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: #64748b; font-weight: 600; }
        table { width: 100%; border-collapse: collapse; font-size: 13px; }
        th { text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: #475569; border-bottom: 2px solid #d9e2ef; padding: 8px 0; }
        td { padding: 7px 0; border-bottom: 1px solid #e8eef6; }
        td:last-child, th:last-child { text-align: right; font-variant-numeric: tabular-nums; }
        .tot td { font-weight: 700; border-bottom: none; padding-top: 10px; }
        .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
        .neto { margin-top: 16px; background: #eef4ff; border: 1px solid #bfd2ff; border-radius: 12px; padding: 12px 16px; display: flex; justify-content: space-between; align-items: baseline; font-weight: 700; }
        .neto span:last-child { font-size: 20px; }
        .cune { margin-top: 18px; padding: 14px; border: 1px solid #d9e2ef; border-radius: 12px; display: flex; gap: 16px; align-items: flex-start; }
        .note { margin-top: 14px; font-size: 12px; color: #475569; }
        .foot { margin-top: 22px; font-size: 11px; color: #64748b; border-top: 1px solid #e2e8f0; padding-top: 10px; }
      </style></head><body><div class="sheet">
      <div class="band">
        <img src="${logoAbs}" alt="">
        <div>
          <h1>Desprendible de nómina</h1>
          <p>${run.tenant_name || ''} · NIT ${run.tenant_nit || '—'} · ${periodLabel}</p>
        </div>
      </div>
      <div class="who">
        <div><b>Trabajador</b>${slip.employee_name}</div>
        <div><b>Documento</b>${slip.document_type || 'CC'} ${slip.document_number}</div>
        <div><b>Cargo</b>${slip.cargo || '—'}</div>
        <div><b>Días</b>${slip.days_worked}</div>
      </div>
      <div class="cols">
        <table>
          <tr><th colspan="2">Devengado</th></tr>
          ${earnedRows}
          <tr class="tot"><td>Total</td><td>${money(lines.totalEarned)}</td></tr>
        </table>
        <table>
          <tr><th colspan="2">Deducciones</th></tr>
          ${deductedRows || '<tr><td colspan="2">Ninguna en este comprobante</td></tr>'}
          <tr class="tot"><td>Total</td><td>${money(lines.totalDeducted)}</td></tr>
        </table>
      </div>
      <div class="neto"><span>Neto a pagar</span><span>${money(lines.neto)}</span></div>
      ${lines.note ? `<p class="note">${lines.note}</p>` : ''}
      ${
        kind === 'mes' && slip.cune
          ? `<div class="cune">
              ${slip.cune_qr_svg ? `<div style="width:120px;height:120px">${slip.cune_qr_svg}</div>` : ''}
              <div>
                <p style="font-weight:700;margin:0 0 6px">Código DIAN de este mes · ${STATUS_LABEL[slip.status] || slip.status}</p>
                <p style="font-family:Consolas,monospace;font-size:11px;word-break:break-all;margin:0;line-height:1.4">${slip.cune}</p>
              </div>
            </div>`
          : ''
      }
      ${
        run.payroll_mode === 'manual'
          ? '<p class="note">Comprobante interno. No es documento de la DIAN.</p>'
          : kind !== 'mes'
            ? '<p class="note">Guía de pago. El código DIAN queda en el mes completo.</p>'
            : slip.cune
              ? ''
              : `<p class="note">${STATUS_LABEL[slip.status] || slip.status}</p>`
      }
      <p class="foot">CDASoft</p>
      </div></body></html>`;
    const w = window.open('', '_blank');
    if (!w) return;
    w.document.write(html);
    w.document.close();
    w.focus();
    w.print();
  };

  return (
    <div className="modal-overlay overflow-y-auto p-4 sm:p-8" role="dialog" aria-modal="true">
      <div className="mx-auto flex min-h-full items-start justify-center py-2 sm:items-center">
        <div className="w-full max-w-5xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-panel">
          <div className="flex items-start justify-between gap-4 border-b border-slate-200 bg-slate-50/90 px-5 py-4 sm:px-7">
            <div className="min-w-0">
              <p className="text-lg font-bold text-slate-900 sm:text-xl">Desprendible</p>
              <p className="mt-0.5 text-sm text-slate-500">{periodLabel}</p>
            </div>
            <button type="button" className="modal-close-btn shrink-0" onClick={onClose} aria-label="Cerrar">
              <X className="mx-auto h-5 w-5" />
            </button>
          </div>

          <div className="space-y-5 p-5 sm:p-7">
            {quincena && (
              <div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {(
                    [
                      ['primera', 'Primera quincena'],
                      ['segunda', 'Segunda quincena'],
                      ['mes', 'Mes completo'],
                    ] as const
                  ).map(([k, label]) => (
                    <button
                      key={k}
                      type="button"
                      className={`module-tab text-center ${kind === k ? 'module-tab-active' : ''}`}
                      onClick={() => onKind(k)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <p className="mt-2 text-xs leading-5 text-slate-500">
                  Primera y segunda son guía de pago. A la DIAN se envía el mes completo, un documento por trabajador.
                </p>
              </div>
            )}

            <div className="overflow-hidden rounded-2xl border border-slate-200">
              <div className="flex items-center gap-3 bg-[#0a1d3d] px-5 py-4 text-white">
                <img src={logoSrc} alt="" className="h-11 w-auto rounded-lg bg-white p-1 object-contain" />
                <div className="min-w-0">
                  <p className="truncate font-semibold">{run.tenant_name || 'CDA'}</p>
                  <p className="text-xs text-slate-300">NIT {run.tenant_nit || '—'}</p>
                </div>
              </div>
              <div className="p-5 sm:p-6">
                <div className="mb-5 grid gap-3 rounded-xl border border-slate-200 bg-slate-50/80 p-4 sm:grid-cols-2">
                  <div className="flex items-center gap-3 sm:col-span-2">
                    <Avatar name={slip.employee_name} />
                    <div className="min-w-0">
                      <p className="font-semibold text-slate-900">{slip.employee_name}</p>
                      <p className="text-sm text-slate-500">
                        {slip.document_type || 'CC'} {slip.document_number}
                        {slip.cargo ? ` · ${slip.cargo}` : ''}
                      </p>
                    </div>
                    <span className="ml-auto hidden text-sm text-slate-500 sm:inline">{slip.days_worked} días</span>
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <AmountPanel title="Devengado">
                    {lines.earned.map((row) => (
                      <MoneyRow key={row.label} label={row.label} value={row.value} hideZero />
                    ))}
                    <div className="mt-2 border-t border-slate-200 pt-2">
                      <MoneyRow label="Total" value={lines.totalEarned} />
                    </div>
                  </AmountPanel>
                  <AmountPanel title="Deducciones">
                    {lines.deducted.some((r) => r.value) ? (
                      lines.deducted.map((row) => (
                        <MoneyRow key={row.label} label={row.label} value={row.value} hideZero />
                      ))
                    ) : (
                      <p className="text-sm text-slate-500">Ninguna en este comprobante</p>
                    )}
                    <div className="mt-2 border-t border-slate-200 pt-2">
                      <MoneyRow label="Total" value={lines.totalDeducted} />
                    </div>
                  </AmountPanel>
                </div>

                <div className="mt-4 flex items-baseline justify-between rounded-xl border border-brand-200 bg-brand-50 px-4 py-3">
                  <span className="text-sm font-semibold text-brand-800">Neto a pagar</span>
                  <span className="text-xl font-bold tabular-nums text-slate-900 sm:text-2xl">{money(lines.neto)}</span>
                </div>
                {lines.note && <p className="mt-3 text-sm text-slate-500">{lines.note}</p>}
                {kind === 'mes' && slip.cune && (
                  <div className="mt-5 flex gap-4 rounded-xl border border-slate-200 bg-white p-4">
                    {slip.cune_qr_svg && (
                      <div
                        className="h-[132px] w-[132px] shrink-0 rounded-xl border border-slate-200 bg-white p-1.5"
                        dangerouslySetInnerHTML={{ __html: slip.cune_qr_svg }}
                      />
                    )}
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-semibold text-slate-900">Código DIAN de este mes</p>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${statusClass(slip.status)}`}
                        >
                          {STATUS_LABEL[slip.status] || slip.status}
                        </span>
                      </div>
                      <p className="mt-2 break-all font-mono text-[11px] leading-4 text-slate-800">{slip.cune}</p>
                      {slip.pending_adjust && (
                        <p className="mt-2 text-xs text-amber-800">
                          Hay una corrección sin enviar. Este código sigue vigente.
                        </p>
                      )}
                      {slip.cune_qr_url && (
                        <a
                          className="mt-2 inline-block text-xs font-semibold text-brand-700 hover:underline"
                          href={slip.cune_qr_url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Abrir en el catálogo DIAN
                        </a>
                      )}
                    </div>
                  </div>
                )}
                {kind === 'mes' && !slip.cune && slip.status === 'enviada' && (
                  <p className="mt-3 text-xs text-slate-500">
                    Enviado a e-Misión. Si aún no aparece el código DIAN, use «Consultar documento» en la liquidación.
                  </p>
                )}
                {run.payroll_mode === 'manual' && (
                  <p className="mt-2 text-xs text-slate-500">Comprobante interno. No es documento de la DIAN.</p>
                )}
                {run.payroll_mode !== 'manual' && kind !== 'mes' && (
                  <p className="mt-2 text-xs text-slate-500">Guía de pago. El código DIAN queda en el mes completo.</p>
                )}
                {run.payroll_mode !== 'manual' && kind === 'mes' && !slip.cune && slip.status !== 'enviada' && (
                  <p className="mt-2 text-xs text-slate-500">{STATUS_LABEL[slip.status] || slip.status}</p>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-5">
              <button type="button" className="btn-corporate-primary inline-flex items-center gap-2" onClick={printSlip}>
                <Printer className="h-4 w-4" /> Imprimir
              </button>
              <button
                type="button"
                className="btn-corporate-muted inline-flex items-center gap-2 px-4"
                onClick={() =>
                  payrollApi.downloadSlipPdf(run.id, slip.id, `desprendible-${slip.document_number}.pdf`)
                }
              >
                <Download className="h-4 w-4" /> Descargar PDF
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Nomina() {
  const queryClient = useQueryClient();
  const brand = useBrand();
  const { showToast } = useToast();
  const now = new Date();
  const [tab, setTab] = useState<'liquidacion' | 'trabajadores'>('liquidacion');
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [form, setForm] = useState<PayrollEmployeeIn>(emptyEmployee());
  const [editingId, setEditingId] = useState<string | null>(null);
  const [fichaOpen, setFichaOpen] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, SlipDraft>>({});
  const [payslip, setPayslip] = useState<{ slipId: string; kind: PayslipKind } | null>(null);
  const [pagosOpen, setPagosOpen] = useState(false);
  const [paidFrom, setPaidFrom] = useState<PayrollPayFrom>('cuenta_principal');
  const [vacEmployeeId, setVacEmployeeId] = useState('');
  const [vacDays, setVacDays] = useState(15);
  const [vacStart, setVacStart] = useState('');
  const [vacEnd, setVacEnd] = useState('');
  const lastCedulaLookup = useRef('');

  const employeesQuery = useQuery({
    queryKey: ['payroll-employees'],
    queryFn: () => payrollApi.listEmployees(),
  });
  const runQuery = useQuery({
    queryKey: ['payroll-run', year, month],
    queryFn: () => payrollApi.currentRun(year, month),
  });
  const recaudoQuery = useQuery({
    queryKey: ['payroll-recaudo'],
    queryFn: () => tesoreriaApi.obtenerResumenRecaudo(),
  });

  const lookupCedula = useMutation({
    mutationFn: (documentNumber: string) => payrollApi.lookupCedula(documentNumber),
    onSuccess: (data, documentNumber) => {
      lastCedulaLookup.current = documentNumber.replace(/\D/g, '');
      setForm((prev) => ({
        ...prev,
        document_number: data.document_number || prev.document_number,
        first_name: data.first_name || prev.first_name,
        other_names: data.other_names ?? prev.other_names,
        first_surname: data.first_surname || prev.first_surname,
        second_surname: data.second_surname ?? prev.second_surname,
        phone: data.phone || prev.phone,
        email: data.email || prev.email,
        address: data.address || prev.address,
      }));
      showToast(
        'success',
        'Cédula',
        data.full_name ? `Datos de ${data.full_name} cargados.` : 'Datos de la cédula cargados.',
      );
    },
    onError: (err) => showToast('error', 'Cédula', extractApiErrorMessage(err, 'No se pudo consultar la cédula.')),
  });

  const requestCedulaLookup = (raw?: string, { force = false } = {}) => {
    const digits = (raw ?? form.document_number).replace(/\D/g, '');
    if (digits.length < 5) return;
    if (!force && lastCedulaLookup.current === digits) return;
    if (lookupCedula.isLoading) return;
    lookupCedula.mutate(digits);
  };

  const closeFicha = () => {
    setFichaOpen(false);
    setEditingId(null);
    lastCedulaLookup.current = '';
    setForm(emptyEmployee());
  };

  const openNewFicha = () => {
    setEditingId(null);
    lastCedulaLookup.current = '';
    setForm(emptyEmployee());
    setFichaOpen(true);
    setTab('trabajadores');
  };

  const openEditFicha = (emp: PayrollEmployee) => {
    setEditingId(emp.id);
    lastCedulaLookup.current = emp.document_number.replace(/\D/g, '');
    setForm(employeeToForm(emp));
    setFichaOpen(true);
    setTab('trabajadores');
  };

  const saveEmployee = useMutation({
    mutationFn: () =>
      editingId ? payrollApi.updateEmployee(editingId, cleanPayload(form)) : payrollApi.createEmployee(cleanPayload(form)),
    onSuccess: () => {
      showToast('success', 'Ficha', editingId ? 'Trabajador actualizado.' : 'Trabajador creado.');
      closeFicha();
      queryClient.invalidateQueries({ queryKey: ['payroll-employees'] });
      queryClient.invalidateQueries({ queryKey: ['payroll-run'] });
    },
    onError: (err) => showToast('error', 'Ficha', extractApiErrorMessage(err, 'No se pudo guardar el trabajador.')),
  });

  const patchSlip = useMutation({
    mutationFn: ({ slipId, payload }: { slipId: string; payload: PayrollSlipPatch }) =>
      payrollApi.patchSlip(runQuery.data!.id, slipId, payload),
    onSuccess: (run, vars) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      const saved = run.slips.find((item) => item.id === vars.slipId);
      if (saved?.status === 'anulada') {
        showToast('success', 'Corrección', 'Guardado. Envíe el documento nuevo solo de esta persona.');
      } else if (saved?.pending_adjust) {
        showToast('success', 'Corrección', 'Corrección guardada. Envíe la nota de ajuste para que la DIAN la autorice.');
      } else {
        showToast('success', 'Novedad', 'Novedad guardada.');
      }
    },
    onError: (err) => showToast('error', 'Novedad', extractApiErrorMessage(err, 'No se pudo guardar la novedad.')),
  });

  const closeRun = useMutation({
    mutationFn: () => payrollApi.closeRun(runQuery.data!.id),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      showToast(
        'success',
        'Mes cerrado',
        run.payroll_mode === 'manual'
          ? 'Los desprendibles quedan como comprobante.'
          : 'Listo para enviar a la DIAN.',
      );
    },
    onError: (err) => showToast('error', 'Mes', extractApiErrorMessage(err, 'No se pudo cerrar el mes.')),
  });

  const reopenRun = useMutation({
    mutationFn: () => payrollApi.reopenRun(runQuery.data!.id),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      showToast('success', 'Mes reabierto', 'Puede corregir y volver a liquidar.');
    },
    onError: (err) => showToast('error', 'Mes', extractApiErrorMessage(err, 'No se pudo reabrir el mes.')),
  });

  const payRun = useMutation({
    mutationFn: (kind: PayrollPayKind) =>
      payrollApi.payRun(runQuery.data!.id, {
        kind,
        paid_from: paidFrom,
        ...(kind === 'vacaciones'
          ? {
              employee_id: vacEmployeeId,
              vacaciones_days: vacDays,
              vacaciones_start: vacStart || undefined,
              vacaciones_end: vacEnd || undefined,
            }
          : {}),
      }),
    onSuccess: (run, kind) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      queryClient.invalidateQueries({ queryKey: ['payroll-recaudo'] });
      const labels: Record<PayrollPayKind, string> = {
        mes: 'Neto del mes pagado.',
        primera: 'Primera quincena pagada.',
        segunda: 'Segunda quincena pagada.',
        pila: 'PILA del CDA pagada.',
        prima: 'Prima pagada.',
        cesantias: 'Cesantías pagadas.',
        intereses: 'Intereses de cesantías pagados.',
        vacaciones: 'Vacaciones pagadas.',
      };
      showToast('success', 'Pago', labels[kind]);
    },
    onError: (err) => showToast('error', 'Pago', extractApiErrorMessage(err, 'No se pudo registrar el pago.')),
  });

  const adjustSlip = useMutation({
    mutationFn: ({ slipId, kind }: { slipId: string; kind: 'reemplazar' | 'eliminar' }) =>
      payrollApi.adjustSlip(runQuery.data!.id, slipId, kind),
    onSuccess: (run, vars) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      const saved = run.slips.find((item) => item.id === vars.slipId);
      const note = saved?.dian_note || '';
      const rejectedNote = /rechaz|errores en campos|vigente el documento anterior/i.test(note);
      if (saved) {
        setDrafts((prev) => ({ ...prev, [saved.id]: draftFromSlip(saved) }));
      }
      if (saved?.status === 'anulada') {
        showToast('success', 'DIAN', 'La DIAN autorizó la anulación. Ese documento ya no está vigente.');
      } else if (!rejectedNote && vars.kind === 'reemplazar' && saved?.status === 'aceptada' && saved.cune && !saved.pending_adjust) {
        showToast('success', 'DIAN', 'La DIAN autorizó la nota de ajuste. El código del mes quedó reemplazado.');
      } else if (!rejectedNote && saved?.status === 'enviada') {
        showToast(
          'success',
          'DIAN',
          vars.kind === 'eliminar'
            ? 'Nota de anulación enviada. El documento anterior sigue vigente hasta que la DIAN responda.'
            : 'Nota de ajuste enviada. El código anterior sigue vigente hasta que la DIAN autorice la nota.',
        );
      } else {
        showToast('error', 'DIAN', note || 'La DIAN no aceptó la nota. Sigue vigente el documento anterior.');
      }
    },
    onError: (err) => showToast('error', 'DIAN', extractApiErrorMessage(err, 'No se pudo enviar la nota de ajuste.')),
  });

  const sendSlip = useMutation({
    mutationFn: (slipId: string) => payrollApi.sendSlip(runQuery.data!.id, slipId),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      showToast('success', 'DIAN', 'Documento del mes enviado a la DIAN.');
    },
    onError: (err) => showToast('error', 'DIAN', extractApiErrorMessage(err, 'No se pudo enviar el documento.')),
  });

  const sendRun = useMutation({
    mutationFn: () => payrollApi.sendRun(runQuery.data!.id),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      showToast('success', 'DIAN', 'Documentos del mes enviados a la DIAN.');
    },
    onError: (err) => showToast('error', 'DIAN', extractApiErrorMessage(err, 'No se pudo enviar el documento.')),
  });

  const shiftMonth = (delta: number) => {
    const d = new Date(year, month - 1 + delta, 1);
    setYear(d.getFullYear());
    setMonth(d.getMonth() + 1);
    setExpandedId(null);
    setDrafts({});
  };

  const run = runQuery.data;
  const open = run?.status === 'abierta';
  const employees = employeesQuery.data ?? [];
  const monthName = MONTHS[month - 1] || '';
  const recaudo = recaudoQuery.data;
  const nombreCuenta = recaudo?.cuenta_principal_nombre;
  const monthPaid = Boolean(run?.paid_at || run?.first_paid_at || run?.pila_paid_at);
  const activeSlip = useMemo(
    () => (payslip ? run?.slips.find((s) => s.id === payslip.slipId) ?? null : null),
    [payslip, run],
  );

  const togglePerson = (slip: PayrollSlip) => {
    setExpandedId((id) => {
      const next = id === slip.id ? null : slip.id;
      if (next) setDrafts((prev) => ({ ...prev, [slip.id]: draftFromSlip(slip) }));
      return next;
    });
  };

  const saveNovedad = (slip: PayrollSlip) => {
    const draft = drafts[slip.id] ?? draftFromSlip(slip);
    patchSlip.mutate({
      slipId: slip.id,
      payload: {
        days_worked: draft.days_worked,
        extra_diurna: draft.extra_diurna,
        extra_nocturna: draft.extra_nocturna,
        extra_domingo: draft.extra_domingo,
        incapacity_days: draft.incapacity_days,
        loan: draft.loan,
        libranza: draft.libranza,
      },
    });
  };

  const heroSubtitle =
    tab === 'trabajadores'
      ? 'La ficha se llena una vez. Cada mes, en Liquidación, solo se anota lo que cambió.'
      : run?.can_send_dian
        ? 'Las quincenas son guía de pago. A la DIAN se envía el mes completo, un documento por trabajador.'
        : 'Se liquida y se imprime. El desprendible no es documento de la DIAN.';

  return (
    <Layout title="Nómina">
      <div className="space-y-6 animate-fade-in">
      <section className="module-hero">
        <p className="module-hero-title">
          <Wallet className="h-7 w-7 text-primary-600" />
          Nómina
        </p>
        <p className="module-hero-subtitle">{heroSubtitle}</p>
      </section>

      <section className="module-tabs">
        <div className="flex gap-2" role="tablist" aria-label="Secciones de nómina">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'liquidacion'}
            className={`module-tab inline-flex items-center gap-2 ${tab === 'liquidacion' ? 'module-tab-active' : ''}`}
            onClick={() => {
              setTab('liquidacion');
              closeFicha();
            }}
          >
            <Wallet className="h-4 w-4" /> Liquidación
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'trabajadores'}
            className={`module-tab inline-flex items-center gap-2 ${tab === 'trabajadores' ? 'module-tab-active' : ''}`}
            onClick={() => setTab('trabajadores')}
          >
            <Users className="h-4 w-4" /> Trabajadores
          </button>
        </div>
      </section>

      {tab === 'trabajadores' && fichaOpen && (
        <form
          className="section-card space-y-6 p-5"
          onSubmit={(e) => {
            e.preventDefault();
            saveEmployee.mutate();
          }}
        >
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
            <div>
              <button type="button" className="mb-1 text-sm font-medium text-brand-700 hover:underline" onClick={closeFicha}>
                ← Volver a trabajadores
              </button>
              <h2 className="text-xl font-bold text-slate-900">{editingId ? 'Ficha del trabajador' : 'Nuevo trabajador'}</h2>
              <p className="text-sm text-slate-500">La ficha se llena una vez. Cada mes solo se anota lo que cambió.</p>
            </div>
          </div>

          <FichaSection title="Identidad">
            <Field label="Tipo de documento">
              <select
                className="input-corporate"
                value={form.document_type}
                onChange={(e) => setForm({ ...form, document_type: e.target.value as PayrollEmployeeIn['document_type'] })}
              >
                <option value="CC">Cédula</option>
                <option value="CE">Cédula extranjería</option>
                <option value="PPT">PPT</option>
              </select>
            </Field>
            <Field label="Número">
              <div className="relative">
                <input
                  className="input-corporate w-full pr-10"
                  required
                  minLength={4}
                  inputMode="numeric"
                  value={form.document_number}
                  onChange={(e) => {
                    lastCedulaLookup.current = '';
                    setForm({ ...form, document_number: e.target.value });
                  }}
                  onBlur={(e) => requestCedulaLookup(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      requestCedulaLookup(form.document_number, { force: true });
                    }
                  }}
                />
                <button
                  type="button"
                  className="absolute right-1 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 disabled:opacity-50"
                  aria-label="Buscar nombre por cédula"
                  disabled={lookupCedula.isLoading || form.document_number.replace(/\D/g, '').length < 5}
                  onClick={() => requestCedulaLookup(form.document_number, { force: true })}
                >
                  <Search className="h-4 w-4" />
                </button>
              </div>
              {lookupCedula.isLoading && <p className="mt-1 text-xs text-slate-500">Consultando nombre...</p>}
            </Field>
            <Field label="Primer nombre">
              <input className="input-corporate" required value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} />
            </Field>
            <Field label="Otros nombres">
              <input className="input-corporate" value={form.other_names || ''} onChange={(e) => setForm({ ...form, other_names: e.target.value })} />
            </Field>
            <Field label="Primer apellido">
              <input className="input-corporate" required value={form.first_surname} onChange={(e) => setForm({ ...form, first_surname: e.target.value })} />
            </Field>
            <Field label="Segundo apellido">
              <input className="input-corporate" value={form.second_surname || ''} onChange={(e) => setForm({ ...form, second_surname: e.target.value })} />
            </Field>
          </FichaSection>

          <FichaSection title="Contrato">
            <Field label="Cargo" className="sm:col-span-2">
              <input className="input-corporate" value={form.cargo || ''} onChange={(e) => setForm({ ...form, cargo: e.target.value })} />
            </Field>
            <Field label="Tipo de contrato">
              <select
                className="input-corporate"
                value={form.contract_type}
                onChange={(e) => setForm({ ...form, contract_type: e.target.value as PayrollEmployeeIn['contract_type'] })}
              >
                {Object.entries(CONTRACT_LABEL).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Forma de pago">
              <select
                className="input-corporate"
                value={form.pay_period}
                onChange={(e) => setForm({ ...form, pay_period: e.target.value as 'mes' | 'quincena' })}
              >
                <option value="mes">Mensual</option>
                <option value="quincena">Quincenal</option>
              </select>
            </Field>
            <Field label="Fecha de ingreso">
              <input className="input-corporate" type="date" required value={form.entry_date} onChange={(e) => setForm({ ...form, entry_date: e.target.value })} />
            </Field>
            <Field label="Fecha de salida">
              <input className="input-corporate" type="date" value={form.exit_date || ''} onChange={(e) => setForm({ ...form, exit_date: e.target.value })} />
            </Field>
            <Field label="Salario mensual">
              <input
                className="input-corporate"
                type="number"
                min={1}
                required
                value={form.salary || ''}
                onChange={(e) => setForm({ ...form, salary: Number(e.target.value) })}
              />
            </Field>
            <label className="flex items-center gap-2 self-end pb-2 text-sm text-slate-700">
              <input type="checkbox" checked={form.integral_salary} onChange={(e) => setForm({ ...form, integral_salary: e.target.checked })} />
              Salario integral
            </label>
          </FichaSection>

          <FichaSection title="Pago">
            <Field label="Medio">
              <select
                className="input-corporate"
                value={form.payment_method}
                onChange={(e) => setForm({ ...form, payment_method: e.target.value as 'efectivo' | 'consignacion' })}
              >
                <option value="efectivo">Efectivo</option>
                <option value="consignacion">Consignación</option>
              </select>
            </Field>
            {form.payment_method === 'consignacion' ? (
              <>
                <Field label="Banco">
                  <input className="input-corporate" value={form.bank_name || ''} onChange={(e) => setForm({ ...form, bank_name: e.target.value })} />
                </Field>
                <Field label="Tipo de cuenta">
                  <select
                    className="input-corporate"
                    value={form.account_type || 'ahorros'}
                    onChange={(e) => setForm({ ...form, account_type: e.target.value as 'ahorros' | 'corriente' })}
                  >
                    <option value="ahorros">Ahorros</option>
                    <option value="corriente">Corriente</option>
                  </select>
                </Field>
                <Field label="Número de cuenta">
                  <input className="input-corporate" value={form.account_number || ''} onChange={(e) => setForm({ ...form, account_number: e.target.value })} />
                </Field>
              </>
            ) : (
              <p className="self-end pb-2 text-sm text-slate-500">Se paga en efectivo. No hace falta cuenta.</p>
            )}
          </FichaSection>

          <FichaSection title="Seguridad social">
            <Field label="EPS">
              <input className="input-corporate" value={form.eps || ''} onChange={(e) => setForm({ ...form, eps: e.target.value })} />
            </Field>
            <Field label="Fondo de pensión">
              <input className="input-corporate" value={form.pension_fund || ''} onChange={(e) => setForm({ ...form, pension_fund: e.target.value })} />
            </Field>
            <Field label="ARL">
              <input className="input-corporate" value={form.arl || ''} onChange={(e) => setForm({ ...form, arl: e.target.value })} />
            </Field>
            <Field label="Clase de riesgo">
              <select className="input-corporate" value={form.risk_class} onChange={(e) => setForm({ ...form, risk_class: Number(e.target.value) })}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {RISK_LABEL[n]}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Caja de compensación" className="sm:col-span-2">
              <input className="input-corporate" value={form.compensation_fund || ''} onChange={(e) => setForm({ ...form, compensation_fund: e.target.value })} />
            </Field>
          </FichaSection>

          <FichaSection title="Contacto">
            <Field label="Celular">
              <input className="input-corporate" value={form.phone || ''} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            </Field>
            <Field label="Correo">
              <input className="input-corporate" type="email" value={form.email || ''} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </Field>
            <Field label="Dirección" className="sm:col-span-2">
              <input className="input-corporate" value={form.address || ''} onChange={(e) => setForm({ ...form, address: e.target.value })} />
            </Field>
            <Field label="Emergencia: nombre">
              <input className="input-corporate" value={form.emergency_name || ''} onChange={(e) => setForm({ ...form, emergency_name: e.target.value })} />
            </Field>
            <Field label="Parentesco">
              <input className="input-corporate" value={form.emergency_relation || ''} onChange={(e) => setForm({ ...form, emergency_relation: e.target.value })} />
            </Field>
            <Field label="Emergencia: celular" className="sm:col-span-2">
              <input className="input-corporate" value={form.emergency_phone || ''} onChange={(e) => setForm({ ...form, emergency_phone: e.target.value })} />
            </Field>
          </FichaSection>

          <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-4">
            <button type="submit" className="btn-corporate-primary" disabled={saveEmployee.isLoading}>
              {saveEmployee.isLoading ? 'Guardando...' : 'Guardar ficha'}
            </button>
            <button type="button" className="btn-corporate-muted px-4" onClick={closeFicha}>
              Cancelar
            </button>
          </div>
        </form>
      )}

      {tab === 'trabajadores' && !fichaOpen && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-xl text-sm text-slate-600">
              Toque una ficha para editarla. El salario y el contrato viven aquí; las novedades del mes van en Liquidación.
            </p>
            <button type="button" className="btn-corporate-primary inline-flex items-center gap-2" onClick={openNewFicha}>
              <Plus className="h-4 w-4" /> Agregar
            </button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {employees.map((emp) => (
              <button
                key={emp.id}
                type="button"
                className="vehicle-card flex items-start gap-3 !p-4 text-left"
                onClick={() => openEditFicha(emp)}
              >
                <Avatar name={employeeFullName(emp)} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-base font-semibold text-slate-900">{employeeFullName(emp)}</p>
                  <p className="truncate text-sm text-slate-600">{emp.cargo || 'Sin cargo'}</p>
                  <p className="mt-2 text-xl font-bold tabular-nums text-slate-900">{money(emp.salary)}</p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                      {emp.document_type} {emp.document_number}
                    </span>
                    <span className="rounded-full bg-brand-50 px-2.5 py-0.5 text-[11px] font-semibold text-brand-800">
                      {emp.pay_period === 'quincena' ? 'Quincenal' : 'Mensual'}
                    </span>
                  </div>
                </div>
              </button>
            ))}
            {employees.length === 0 && (
              <div className="section-card p-8 text-center text-sm text-slate-500 sm:col-span-2">
                Aún no hay trabajadores. Agregue la primera ficha para poder liquidar el mes.
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'liquidacion' && (
        <div className="space-y-5">
          <section className="section-card p-4 sm:p-5">
            <div className="flex items-center justify-center gap-3">
              <button type="button" className="btn-corporate-muted px-2" onClick={() => shiftMonth(-1)} aria-label="Mes anterior">
                <ChevronLeft className="h-5 w-5" />
              </button>
              <div className="min-w-0 text-center">
                <p className="kpi-label">Periodo</p>
                <h2 className="text-2xl font-bold text-slate-900 sm:text-3xl">
                  {monthName} {year}
                </h2>
                <div className="mt-2 flex flex-wrap items-center justify-center gap-1.5">
                  {run ? (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
                        run.status === 'cerrada'
                          ? 'bg-slate-100 text-slate-700 ring-1 ring-slate-200'
                          : 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200'
                      }`}
                    >
                      {run.status === 'cerrada' ? 'Cerrado' : 'Abierto'}
                    </span>
                  ) : null}
                  {run?.payroll_mode === 'production' ? (
                    <span className="rounded-full bg-brand-50 px-2.5 py-0.5 text-[11px] font-semibold text-brand-800 ring-1 ring-brand-200">
                      {run.payroll_used ?? 0} / {run.payroll_quota ?? 0} documentos
                    </span>
                  ) : null}
                </div>
                {run?.smmlv ? (
                  <p className="mt-2 text-xs text-slate-500">
                    Mínimo {year} {money(run.smmlv)} · Auxilio {money(run.auxilio_transporte || 0)} · Hora de{' '}
                    {run.hours_in_month} · Domingo {String(run.sunday_factor ?? '').replace('.', ',')}
                  </p>
                ) : null}
              </div>
              <button type="button" className="btn-corporate-muted px-2" onClick={() => shiftMonth(1)} aria-label="Mes siguiente">
                <ChevronRight className="h-5 w-5" />
              </button>
            </div>
          </section>

          {runQuery.isLoading && <p className="text-center text-sm text-slate-500">Abriendo el mes...</p>}
          {runQuery.isError && (
            <p className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              {extractApiErrorMessage(runQuery.error, 'No se pudo abrir este mes.')}
            </p>
          )}

          {run && (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Stat label="Personas" value={String(run.people_count)} icon={Users} />
              <Stat label="Neto del mes" value={money(run.neto_total || 0)} icon={Wallet} />
              <Stat label="Primera quincena" value={money(run.primera_total || 0)} icon={CalendarDays} />
              <Stat label="Segunda quincena" value={money(run.segunda_total || 0)} icon={CalendarDays} />
            </div>
          )}

          {run && run.people_count > 0 && (
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="section-card p-5">
                <div className="mb-4 flex items-start gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
                    <Landmark className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">PILA del CDA</h3>
                    <p className="text-sm text-slate-500">Aporte del empleador de este mes. No se descuenta del trabajador.</p>
                  </div>
                </div>
                <MoneyRow label="Pensión 12%" value={run.pila_pension || 0} />
                <MoneyRow label="ARL" value={run.pila_arl || 0} />
                <MoneyRow label="Caja 4%" value={run.pila_caja || 0} />
                <MoneyRow label="Salud 8,5%" value={run.pila_salud || 0} />
                <MoneyRow label="SENA 2%" value={run.pila_sena || 0} />
                <MoneyRow label="ICBF 3%" value={run.pila_icbf || 0} />
                <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                  <MoneyRow label="Total PILA" value={run.pila_amount || 0} />
                </div>
                {run.exonerado_parafiscales && (
                  <p className="mt-3 text-sm text-slate-500">
                    Este mes el CDA está exonerado de salud, SENA e ICBF: ningún salario llega a 10 mínimos.
                  </p>
                )}
              </div>
              <div className="section-card p-5">
                <div className="mb-4 flex items-start gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
                    <Building2 className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">Prestaciones causadas</h3>
                    <p className="text-sm text-slate-500">Se van acumulando. Todavía no se pagan.</p>
                  </div>
                </div>
                <MoneyRow label="Prima del semestre" value={run.prima_amount || 0} />
                <MoneyRow label="Cesantías del año" value={run.cesantias_amount || 0} />
                <MoneyRow label="Intereses 12%" value={run.intereses_amount || 0} />
                <MoneyRow
                  label={`Vacaciones · ${daysLabel(run.vacaciones_days || 0)} días`}
                  value={run.vacaciones_amount || 0}
                />
                <p className="mt-3 text-sm text-slate-500">
                  Prima en junio y diciembre. Intereses en enero. Cesantías en febrero. Vacaciones, cuando la persona las tome.
                </p>
              </div>
            </div>
          )}

          <div className="space-y-3">
            {(run?.slips ?? []).map((slip) => {
              const expanded = expandedId === slip.id;
              const draft = drafts[slip.id] ?? draftFromSlip(slip);
              const canEdit = Boolean(open || slip.status === 'aceptada' || slip.status === 'anulada');
              return (
                <article key={slip.id} className={`vehicle-card overflow-hidden border-l-4 !p-0 ${statusBarClass(slip.status)}`}>
                  <button
                    type="button"
                    className="flex w-full items-center gap-3 p-4 text-left"
                    onClick={() => togglePerson(slip)}
                    aria-expanded={expanded}
                  >
                    <Avatar name={slip.employee_name} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-base font-semibold text-slate-900">{slip.employee_name}</p>
                      <p className="truncate text-sm text-slate-500">
                        {slip.document_type || 'CC'} {slip.document_number}
                        {slip.cargo ? ` · ${slip.cargo}` : ''}
                        {` · ${slip.pay_period === 'quincena' ? 'Quincenal' : 'Mensual'}`}
                      </p>
                      {slip.dian_note && /vigente el documento anterior|errores en campos|rechaz/i.test(slip.dian_note) && (
                        <p className="truncate text-xs text-rose-700">{slip.dian_note}</p>
                      )}
                    </div>
                    <span className="hidden items-center gap-2 sm:flex">
                      <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${statusClass(slip.status)}`}>
                        {STATUS_LABEL[slip.status] || slip.status}
                      </span>
                      {slip.pending_adjust && slip.status === 'aceptada' && (
                        <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-amber-800 ring-1 ring-amber-200">
                          Corrección
                        </span>
                      )}
                    </span>
                    <span className="text-right">
                      <span className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500">Neto</span>
                      <span className="block text-lg font-bold tabular-nums text-slate-900">{money(slip.neto)}</span>
                    </span>
                    <ChevronDown className={`h-5 w-5 shrink-0 text-slate-400 transition ${expanded ? 'rotate-180' : ''}`} />
                  </button>

                  {expanded && (
                    <div className="space-y-5 border-t border-slate-100 bg-slate-50/40 px-4 pb-4 pt-4">
                      <div className="grid gap-4 md:grid-cols-3">
                        <AmountPanel title="Devengado">
                          <MoneyRow label="Sueldo" value={slip.sueldo} />
                          <MoneyRow label="Auxilio" value={slip.auxilio} hideZero />
                          <MoneyRow label="Extra diurna" value={slip.extra_diurna_pago} hideZero />
                          <MoneyRow label="Extra nocturna" value={slip.extra_nocturna_pago} hideZero />
                          <MoneyRow label="Domingo o festivo" value={slip.extra_domingo_pago} hideZero />
                          <MoneyRow label="Incapacidad" value={slip.incapacidad} hideZero />
                          <div className="mt-2 border-t border-slate-200 pt-2">
                            <MoneyRow label="Total" value={slip.devengado} />
                          </div>
                        </AmountPanel>
                        <AmountPanel title="Deducciones">
                          <MoneyRow label="Salud 4%" value={slip.salud} />
                          <MoneyRow label="Pensión 4%" value={slip.pension} />
                          <MoneyRow label="Solidaridad" value={slip.solidaridad} hideZero />
                          <MoneyRow label="Préstamo" value={slip.loan} hideZero />
                          <MoneyRow label="Libranza" value={slip.libranza} hideZero />
                          <div className="mt-2 border-t border-slate-200 pt-2">
                            <MoneyRow label="Total" value={slip.deducido} />
                          </div>
                        </AmountPanel>
                        <AmountPanel title="A pagar">
                          {slip.pay_period === 'quincena' && (
                            <>
                              <MoneyRow label="Primera quincena" value={slip.primera_quincena} />
                              <MoneyRow label="Segunda quincena" value={slip.segunda_quincena} />
                            </>
                          )}
                          <MoneyRow label="Neto del mes" value={slip.neto} />
                          <p className="mt-3 kpi-label">Causado</p>
                          <MoneyRow label="Prima" value={slip.prima_causada || 0} />
                          <MoneyRow label="Cesantías" value={slip.cesantias_causadas || 0} />
                          <MoneyRow
                            label={`Vacaciones · ${daysLabel(slip.vacaciones_dias || 0)} d`}
                            value={slip.vacaciones_causadas || 0}
                          />
                        </AmountPanel>
                      </div>

                      <div className="rounded-xl border border-slate-200 bg-white p-4">
                        <p className="mb-3 kpi-label">Novedad del mes</p>
                        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                          {(
                            [
                              ['days_worked', 'Días trabajados', '1'],
                              ['extra_diurna', 'Hora extra diurna', '0.01'],
                              ['extra_nocturna', 'Hora extra nocturna', '0.01'],
                              ['extra_domingo', 'Domingo o festivo', '0.01'],
                              ['incapacity_days', 'Días de incapacidad', '1'],
                              ['loan', 'Préstamo', '1'],
                              ['libranza', 'Libranza', '1'],
                            ] as const
                          ).map(([field, label, step]) => (
                            <Field key={field} label={label}>
                              <input
                                className="input-corporate"
                                type="number"
                                step={step}
                                min={0}
                                disabled={!canEdit}
                                value={draft[field]}
                                onChange={(e) =>
                                  setDrafts((prev) => ({
                                    ...prev,
                                    [slip.id]: { ...draft, [field]: Number(e.target.value) },
                                  }))
                                }
                              />
                            </Field>
                          ))}
                        </div>
                      </div>

                      {slip.pending_adjust && slip.status === 'aceptada' && (
                        <p className="text-sm text-amber-800">
                          Hay una corrección sin enviar. El código DIAN vigente no cambia hasta que la nota de ajuste sea autorizada.
                        </p>
                      )}
                      {slip.status === 'anulada' && (
                        <p className="text-sm text-slate-600">
                          La anulación ya quedó. Corrija aquí solo a esta persona y envíe un documento nuevo, con otro consecutivo. El mes de los demás no se abre.
                        </p>
                      )}
                      <div className="flex flex-wrap gap-2">
                        {canEdit && (
                          <button
                            type="button"
                            className="btn-corporate-primary"
                            disabled={patchSlip.isLoading}
                            onClick={() => saveNovedad(slip)}
                          >
                            {patchSlip.isLoading
                              ? 'Guardando...'
                              : slip.status === 'aceptada'
                                ? 'Guardar corrección'
                                : slip.status === 'anulada'
                                  ? 'Guardar para el documento nuevo'
                                  : 'Guardar novedad'}
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn-corporate-muted px-4"
                          onClick={() =>
                            setPayslip({
                              slipId: slip.id,
                              kind: slip.pay_period === 'quincena' ? 'primera' : 'mes',
                            })
                          }
                        >
                          Ver desprendible
                        </button>
                        {!open && run?.can_send_dian && slip.status === 'aceptada' && slip.pending_adjust && (
                          <button
                            type="button"
                            className="btn-corporate-primary"
                            disabled={adjustSlip.isLoading}
                            onClick={() => {
                              if (
                                window.confirm(
                                  `¿Enviar la nota de ajuste de ${slip.employee_name}? Reemplaza el documento autorizado. Si la DIAN la rechaza, queda el código anterior.`,
                                )
                              ) {
                                adjustSlip.mutate({ slipId: slip.id, kind: 'reemplazar' });
                              }
                            }}
                          >
                            Enviar nota de ajuste
                          </button>
                        )}
                        {!open && run?.can_send_dian && slip.status === 'aceptada' && (
                          <button
                            type="button"
                            className="btn-corporate-muted px-4"
                            disabled={adjustSlip.isLoading}
                            onClick={() => {
                              if (
                                window.confirm(
                                  `¿Anular en la DIAN el documento de ${slip.employee_name}? No se borra: se envía una nota que lo deja sin efecto. Si la DIAN la rechaza, el documento sigue vigente.`,
                                )
                              ) {
                                adjustSlip.mutate({ slipId: slip.id, kind: 'eliminar' });
                              }
                            }}
                          >
                            Anular en la DIAN
                          </button>
                        )}
                        {!open && run?.can_send_dian && slip.status !== 'aceptada' && (
                          <button
                            type="button"
                            className="btn-corporate-primary"
                            disabled={sendSlip.isLoading}
                            onClick={() => {
                              if (
                                window.confirm(
                                  slip.status === 'enviada'
                                    ? `¿Consultar en la DIAN el documento de ${slip.employee_name}?`
                                    : slip.status === 'anulada'
                                      ? `¿Enviar un documento nuevo de ${slip.employee_name}? Lleva otro consecutivo. El anulado no se reutiliza y los demás empleados no se envían.`
                                      : `¿Enviar el documento del mes de ${slip.employee_name} a la DIAN?`,
                                )
                              ) {
                                sendSlip.mutate(slip.id);
                              }
                            }}
                          >
                            {slip.status === 'enviada'
                              ? slip.adjust_kind
                                ? 'Consultar nota de ajuste'
                                : 'Consultar documento'
                              : slip.status === 'anulada'
                                ? 'Enviar documento nuevo'
                                : 'Enviar a la DIAN'}
                          </button>
                        )}
                      </div>
                      {slip.dian_note && (
                        <p className="text-sm text-slate-600">{slip.dian_note}</p>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
            {run && run.slips.length === 0 && (
              <div className="section-card p-8 text-center text-sm text-slate-500">
                No hay personas en este mes. Cree la ficha en Trabajadores con fecha de ingreso.
              </div>
            )}
          </div>

          {run && run.people_count > 0 && (
            <div className="section-card space-y-2 p-4">
              {open ? (
                <button
                  type="button"
                  className="btn-corporate-primary w-full py-3"
                  disabled={closeRun.isLoading}
                  onClick={() => {
                    if (
                      window.confirm(
                        run.can_send_dian
                          ? '¿Cerrar este mes? Después puede enviar el documento de cada trabajador a la DIAN.'
                          : '¿Cerrar este mes? No se envía a la DIAN.',
                      )
                    ) {
                      closeRun.mutate();
                    }
                  }}
                >
                  {closeRun.isLoading ? 'Cerrando...' : `Cerrar ${monthName.toLowerCase()}`}
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-corporate-muted w-full py-3"
                  disabled={reopenRun.isLoading || monthPaid}
                  onClick={() => reopenRun.mutate()}
                >
                  {reopenRun.isLoading ? 'Reabriendo...' : monthPaid ? 'Mes pagado' : 'Reabrir mes'}
                </button>
              )}
              {!open && run.can_send_dian ? (
                <button
                  type="button"
                  className="btn-corporate-muted w-full py-3"
                  disabled={sendRun.isLoading}
                  onClick={() => {
                    if (window.confirm('¿Enviar a la DIAN el documento del mes de las personas que faltan?')) {
                      sendRun.mutate();
                    }
                  }}
                >
                  {sendRun.isLoading ? 'Enviando...' : 'Enviar documentos del mes'}
                </button>
              ) : null}
            </div>
          )}

          {run && run.people_count > 0 && (
            <article className="vehicle-card overflow-hidden !p-0">
              <button
                type="button"
                className="flex w-full items-center gap-3 p-4 text-left"
                onClick={() => setPagosOpen((v) => !v)}
                aria-expanded={pagosOpen}
              >
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
                  <Banknote className="h-5 w-5" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-base font-semibold text-slate-900">Pagos</p>
                  <p className="text-sm text-slate-500">
                    Recaudo (cuenta, Nequi o Daviplata). No caja fuerte.
                  </p>
                </div>
                <ChevronDown className={`h-5 w-5 shrink-0 text-slate-400 transition ${pagosOpen ? 'rotate-180' : ''}`} />
              </button>
              {pagosOpen && (
                <div className="space-y-4 border-t border-slate-100 bg-slate-50/40 px-4 pb-4 pt-4">
                  <p className="text-sm text-slate-500">
                    El neto y la PILA piden el mes cerrado. Primera quincena se puede pagar con el mes abierto.
                  </p>
                  <Field label="Pagar desde">
                    <select
                      className="input-corporate max-w-md"
                      value={paidFrom}
                      onChange={(e) => setPaidFrom(e.target.value as PayrollPayFrom)}
                    >
                      {(['cuenta_principal', 'nequi', 'daviplata'] as PayrollPayFrom[]).map((id) => (
                        <option key={id} value={id}>
                          {recaudoName(id, nombreCuenta)} · {money(Number(recaudo?.saldos?.[id] || 0))}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <div className="space-y-2">
                    {(
                      [
                        {
                          kind: 'mes' as PayrollPayKind,
                          label: 'Neto del mes',
                          amount: run.neto_total || 0,
                          paid: Boolean(run.paid_at && !run.first_paid_at),
                          blocked: Boolean(run.first_paid_at),
                          needClosed: true,
                        },
                        {
                          kind: 'primera' as PayrollPayKind,
                          label: 'Primera quincena',
                          amount: run.primera_total || 0,
                          paid: Boolean(run.first_paid_at),
                          blocked: Boolean(run.paid_at && !run.first_paid_at),
                          needClosed: false,
                        },
                        {
                          kind: 'segunda' as PayrollPayKind,
                          label: 'Segunda quincena',
                          amount: run.segunda_total || 0,
                          paid: Boolean(run.second_paid_at),
                          blocked: !run.first_paid_at,
                          needClosed: true,
                        },
                        {
                          kind: 'pila' as PayrollPayKind,
                          label: 'PILA del CDA',
                          amount: run.pila_amount || 0,
                          paid: Boolean(run.pila_paid_at),
                          blocked: false,
                          needClosed: true,
                        },
                        {
                          kind: 'prima' as PayrollPayKind,
                          label: month === 6 || month === 12 ? 'Prima de este semestre' : 'Prima (junio o diciembre)',
                          amount: run.prima_a_pagar || 0,
                          paid: Boolean(run.prima_pagada),
                          blocked: month !== 6 && month !== 12,
                          needClosed: true,
                        },
                        {
                          kind: 'intereses' as PayrollPayKind,
                          label: run.intereses_anio ? `Intereses ${run.intereses_anio}` : 'Intereses (enero)',
                          amount: run.intereses_a_pagar || 0,
                          paid: Boolean(run.intereses_pagados),
                          blocked: month !== 1,
                          needClosed: true,
                        },
                        {
                          kind: 'cesantias' as PayrollPayKind,
                          label: run.cesantias_anio ? `Cesantías ${run.cesantias_anio}` : 'Cesantías (febrero)',
                          amount: run.cesantias_a_pagar || 0,
                          paid: Boolean(run.cesantias_pagadas),
                          blocked: month !== 2,
                          needClosed: true,
                        },
                      ] as const
                    ).map((row) => {
                      const disabled =
                        row.paid ||
                        row.blocked ||
                        row.amount <= 0 ||
                        payRun.isLoading ||
                        (row.needClosed && open);
                      return (
                        <div key={row.kind} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-3">
                          <div>
                            <p className="text-sm text-slate-700">{row.label}</p>
                            <p className="text-base font-bold tabular-nums text-slate-900">{money(row.amount)}</p>
                          </div>
                          {row.paid ? (
                            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 ring-1 ring-emerald-200">
                              Pagado
                            </span>
                          ) : (
                            <button
                              type="button"
                              className="btn-corporate-primary"
                              disabled={disabled}
                              onClick={() => {
                                if (
                                  window.confirm(
                                    `¿Pagar ${row.label.toLowerCase()} por ${money(row.amount)} desde ${recaudoName(paidFrom, nombreCuenta)}?`,
                                  )
                                ) {
                                  payRun.mutate(row.kind);
                                }
                              }}
                            >
                              Pagar
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                  <div className="rounded-xl border border-slate-200 bg-white p-4">
                    <p className="mb-3 text-sm font-semibold text-slate-800">Vacaciones</p>
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                      <Field label="Persona">
                        <select
                          className="input-corporate"
                          value={vacEmployeeId}
                          onChange={(e) => setVacEmployeeId(e.target.value)}
                        >
                          <option value="">Elegir</option>
                          {run.slips.map((slip) => (
                            <option key={slip.id} value={slip.employee_id}>
                              {slip.employee_name}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Días">
                        <input
                          className="input-corporate"
                          type="number"
                          min={1}
                          max={30}
                          value={vacDays}
                          onChange={(e) => setVacDays(Number(e.target.value))}
                        />
                      </Field>
                      <Field label="Desde">
                        <input className="input-corporate" type="date" value={vacStart} onChange={(e) => setVacStart(e.target.value)} />
                      </Field>
                      <Field label="Hasta">
                        <input className="input-corporate" type="date" value={vacEnd} onChange={(e) => setVacEnd(e.target.value)} />
                      </Field>
                    </div>
                    <button
                      type="button"
                      className="btn-corporate-primary mt-3"
                      disabled={payRun.isLoading || !vacEmployeeId || vacDays < 1}
                      onClick={() => {
                        const person = run.slips.find((s) => s.employee_id === vacEmployeeId);
                        if (
                          window.confirm(
                            `¿Pagar ${vacDays} días de vacaciones a ${person?.employee_name || 'esa persona'} desde ${recaudoName(paidFrom, nombreCuenta)}?`,
                          )
                        ) {
                          payRun.mutate('vacaciones');
                        }
                      }}
                    >
                      Pagar vacaciones
                    </button>
                  </div>
                </div>
              )}
            </article>
          )}
        </div>
      )}

      {payslip && run && activeSlip && (
        <PayslipModal
          run={run}
          slip={activeSlip}
          kind={payslip.kind}
          logoSrc={brand.logoSrc}
          onKind={(kind) => setPayslip({ ...payslip, kind })}
          onClose={() => setPayslip(null)}
        />
      )}
      </div>
    </Layout>
  );
}
