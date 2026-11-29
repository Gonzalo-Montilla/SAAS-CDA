import { useMemo, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Plus,
  Printer,
  Search,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import Layout from '../components/Layout';
import { useBrand } from '../contexts/BrandContext';
import {
  payrollApi,
  type PayrollEmployee,
  type PayrollEmployeeIn,
  type PayrollRun,
  type PayrollSlip,
  type PayrollSlipPatch,
} from '../api/payroll';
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

function FichaSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <h3 className="border-b border-slate-200 pb-1 text-sm font-semibold text-slate-900">{title}</h3>
      <div className="grid gap-3 sm:grid-cols-2">{children}</div>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="section-card p-4">
      <p className="kpi-label">{label}</p>
      <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">{value}</p>
    </div>
  );
}

function MoneyRow({ label, value, hideZero }: { label: string; value: number; hideZero?: boolean }) {
  if (hideZero && !value) return null;
  return (
    <div className="flex items-baseline justify-between gap-4 py-0.5">
      <span className="text-sm text-slate-600">{label}</span>
      <span className="tabular-nums text-sm font-medium text-slate-900">{money(value)}</span>
    </div>
  );
}

function statusClass(status: string): string {
  if (status === 'por_revisar') return 'bg-emerald-50 text-emerald-800 ring-emerald-200';
  if (status === 'comprobante') return 'bg-slate-100 text-slate-700 ring-slate-200';
  if (status === 'aceptada') return 'bg-sky-50 text-sky-800 ring-sky-200';
  if (status === 'devuelta' || status === 'anulada') return 'bg-rose-50 text-rose-800 ring-rose-200';
  return 'bg-amber-50 text-amber-800 ring-amber-200';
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
    note: null as string | null,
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
      .map((r) => `<tr><td>${r.label}</td><td style="text-align:right">${money(r.value)}</td></tr>`)
      .join('');
    const deductedRows = lines.deducted
      .filter((r) => r.value)
      .map((r) => `<tr><td>${r.label}</td><td style="text-align:right">${money(r.value)}</td></tr>`)
      .join('');
    const html = `<!doctype html><html><head><meta charset="utf-8"><title>Desprendible</title>
      <style>
        body { font-family: Arial, sans-serif; color: #0f172a; padding: 24px; }
        h1 { font-size: 18px; margin: 0 0 4px; text-align: center; }
        .sub { text-align: center; color: #475569; font-size: 12px; margin: 0; }
        table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }
        td { padding: 4px 0; border-bottom: 1px solid #e2e8f0; }
        .tot { font-weight: 700; }
        .note { margin-top: 16px; font-size: 12px; color: #475569; }
      </style></head><body>
      <h1>Desprendible de nómina</h1>
      <p class="sub">${run.tenant_name || ''} · NIT ${run.tenant_nit || '—'}</p>
      <p class="sub">${periodLabel}</p>
      <p><b>Trabajador:</b> ${slip.employee_name}<br>
      <b>Documento:</b> ${slip.document_type || 'CC'} ${slip.document_number}<br>
      <b>Cargo:</b> ${slip.cargo || '—'} · <b>Días:</b> ${slip.days_worked}</p>
      <table>
        <tr class="tot"><td>Devengado</td><td></td></tr>
        ${earnedRows}
        <tr class="tot"><td>Total devengado</td><td style="text-align:right">${money(lines.totalEarned)}</td></tr>
        <tr class="tot"><td>Deducciones</td><td></td></tr>
        ${deductedRows || '<tr><td colspan="2">Ninguna en este comprobante</td></tr>'}
        <tr class="tot"><td>Total deducido</td><td style="text-align:right">${money(lines.totalDeducted)}</td></tr>
        <tr class="tot"><td>Neto a pagar</td><td style="text-align:right">${money(lines.neto)}</td></tr>
      </table>
      ${lines.note ? `<p class="note">${lines.note}</p>` : ''}
      <p class="note">${
        run.payroll_mode === 'manual'
          ? 'Comprobante interno. No es documento de la DIAN.'
          : STATUS_LABEL[slip.status] || slip.status
      }</p>
      </body></html>`;
    const w = window.open('', '_blank');
    if (!w) return;
    w.document.write(html);
    w.document.close();
    w.focus();
    w.print();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4" role="dialog" aria-modal="true">
      <div className="modal-panel w-full max-w-2xl p-5">
        <div className="modal-header-sticky -mx-5 -mt-5 flex items-start justify-between gap-3 px-5 py-4">
          <div>
            <p className="text-lg font-semibold text-slate-900">Desprendible</p>
            <p className="text-sm text-slate-500">{periodLabel}</p>
          </div>
          <button type="button" className="modal-close-btn" onClick={onClose} aria-label="Cerrar">
            <X className="mx-auto h-5 w-5" />
          </button>
        </div>

        {quincena && (
          <div className="mb-4 flex gap-2">
            {(['primera', 'segunda', 'mes'] as const).map((k) => (
              <button
                key={k}
                type="button"
                className={`module-tab ${kind === k ? 'module-tab-active' : ''}`}
                onClick={() => onKind(k)}
              >
                {k === 'primera' ? 'Primera' : k === 'segunda' ? 'Segunda' : 'Mes'}
              </button>
            ))}
          </div>
        )}

        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-4 flex items-center gap-3 border-b border-slate-100 pb-4">
            <img src={logoSrc} alt="" className="h-10 w-auto object-contain" />
            <div>
              <p className="font-semibold text-slate-900">{run.tenant_name || 'CDA'}</p>
              <p className="text-xs text-slate-500">NIT {run.tenant_nit || '—'}</p>
            </div>
          </div>
          <p className="text-sm font-semibold text-slate-900">{slip.employee_name}</p>
          <p className="text-sm text-slate-500">
            {slip.document_type || 'CC'} {slip.document_number}
            {slip.cargo ? ` · ${slip.cargo}` : ''} · {slip.days_worked} días
          </p>

          <div className="mt-4 grid gap-6 sm:grid-cols-2">
            <div>
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Devengado</p>
              {lines.earned.map((row) => (
                <MoneyRow key={row.label} label={row.label} value={row.value} hideZero />
              ))}
              <div className="mt-2 border-t border-slate-200 pt-2">
                <MoneyRow label="Total" value={lines.totalEarned} />
              </div>
            </div>
            <div>
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Deducciones</p>
              {lines.deducted.some((r) => r.value) ? (
                lines.deducted.map((row) => <MoneyRow key={row.label} label={row.label} value={row.value} hideZero />)
              ) : (
                <p className="text-sm text-slate-500">Ninguna en este comprobante</p>
              )}
              <div className="mt-2 border-t border-slate-200 pt-2">
                <MoneyRow label="Total" value={lines.totalDeducted} />
              </div>
            </div>
          </div>

          <div className="mt-4 flex items-baseline justify-between border-t border-slate-200 pt-3">
            <span className="text-sm font-semibold text-slate-700">Neto a pagar</span>
            <span className="text-xl font-semibold tabular-nums text-slate-900">{money(lines.neto)}</span>
          </div>
          {lines.note && <p className="mt-3 text-sm text-slate-500">{lines.note}</p>}
          <p className="mt-2 text-xs text-slate-500">
            {run.payroll_mode === 'manual'
              ? 'Comprobante interno. No es documento de la DIAN.'
              : STATUS_LABEL[slip.status] || slip.status}
          </p>
        </div>

        <div className="modal-footer-sticky -mx-5 flex flex-wrap gap-2 px-5">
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
  );
}

export default function Nomina() {
  const queryClient = useQueryClient();
  const brand = useBrand();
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
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lastCedulaLookup = useRef('');

  const employeesQuery = useQuery({
    queryKey: ['payroll-employees'],
    queryFn: () => payrollApi.listEmployees(),
  });
  const runQuery = useQuery({
    queryKey: ['payroll-run', year, month],
    queryFn: () => payrollApi.currentRun(year, month),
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
      setError(null);
      setFeedback(data.full_name ? `Datos de ${data.full_name} cargados.` : 'Datos de la cédula cargados.');
    },
    onError: (err) => setError(extractApiErrorMessage(err, 'No se pudo consultar la cédula.')),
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
    setFeedback(null);
    setError(null);
  };

  const openEditFicha = (emp: PayrollEmployee) => {
    setEditingId(emp.id);
    lastCedulaLookup.current = emp.document_number.replace(/\D/g, '');
    setForm(employeeToForm(emp));
    setFichaOpen(true);
    setTab('trabajadores');
    setFeedback(null);
    setError(null);
  };

  const saveEmployee = useMutation({
    mutationFn: () =>
      editingId ? payrollApi.updateEmployee(editingId, cleanPayload(form)) : payrollApi.createEmployee(cleanPayload(form)),
    onSuccess: () => {
      setFeedback(editingId ? 'Trabajador actualizado.' : 'Trabajador creado.');
      setError(null);
      closeFicha();
      queryClient.invalidateQueries({ queryKey: ['payroll-employees'] });
      queryClient.invalidateQueries({ queryKey: ['payroll-run'] });
    },
    onError: (err) => setError(extractApiErrorMessage(err, 'No se pudo guardar el trabajador.')),
  });

  const patchSlip = useMutation({
    mutationFn: ({ slipId, payload }: { slipId: string; payload: PayrollSlipPatch }) =>
      payrollApi.patchSlip(runQuery.data!.id, slipId, payload),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      setError(null);
      setFeedback('Novedad guardada.');
    },
    onError: (err) => setError(extractApiErrorMessage(err, 'No se pudo guardar la novedad.')),
  });

  const closeRun = useMutation({
    mutationFn: () => payrollApi.closeRun(runQuery.data!.id),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      setFeedback(
        run.payroll_mode === 'manual'
          ? 'Mes cerrado. Los desprendibles quedan como comprobante.'
          : 'Mes cerrado. Listo para enviar a la DIAN.',
      );
    },
    onError: (err) => setError(extractApiErrorMessage(err, 'No se pudo cerrar el mes.')),
  });

  const reopenRun = useMutation({
    mutationFn: () => payrollApi.reopenRun(runQuery.data!.id),
    onSuccess: (run) => {
      queryClient.setQueryData(['payroll-run', year, month], run);
      setFeedback('Mes reabierto. Puede corregir y volver a liquidar.');
    },
    onError: (err) => setError(extractApiErrorMessage(err, 'No se pudo reabrir el mes.')),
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

  return (
    <Layout title="Nómina">
      <section className="module-tabs mb-4">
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

      {feedback && <p className="mb-3 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{feedback}</p>}
      {error && <p className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</p>}

      {tab === 'trabajadores' && fichaOpen && (
        <form
          className="section-card space-y-6 p-5"
          onSubmit={(e) => {
            e.preventDefault();
            saveEmployee.mutate();
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <button type="button" className="mb-1 text-sm font-medium text-slate-600 hover:text-slate-900" onClick={closeFicha}>
                ← Volver a trabajadores
              </button>
              <h2 className="text-xl font-semibold text-slate-900">{editingId ? 'Ficha del trabajador' : 'Nuevo trabajador'}</h2>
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

          <div className="flex gap-2">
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
          <div className="flex flex-wrap items-start justify-between gap-3">
            <p className="max-w-xl text-sm text-slate-600">
              La ficha se llena una vez. Cada mes, en Liquidación, solo se anota lo que cambió: extras, incapacidad, préstamo o libranza.
            </p>
            <button type="button" className="btn-corporate-primary inline-flex items-center gap-2" onClick={openNewFicha}>
              <Plus className="h-4 w-4" /> Agregar
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {employees.map((emp) => (
              <button
                key={emp.id}
                type="button"
                className="section-card p-4 text-left hover:border-slate-300"
                onClick={() => openEditFicha(emp)}
              >
                <p className="text-base font-semibold text-slate-900">{employeeFullName(emp)}</p>
                <p className="text-sm text-slate-600">{emp.cargo || 'Sin cargo'}</p>
                <p className="mt-2 text-lg font-semibold tabular-nums text-slate-900">{money(emp.salary)}</p>
                <p className="text-xs text-slate-500">
                  {emp.document_type} {emp.document_number} · {emp.pay_period === 'quincena' ? 'Quincenal' : 'Mensual'}
                </p>
              </button>
            ))}
            {employees.length === 0 && (
              <div className="section-card p-6 text-sm text-slate-500 sm:col-span-2">
                Aún no hay trabajadores. Agregue la primera ficha para poder liquidar el mes.
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'liquidacion' && (
        <div className="space-y-5">
          <p className="text-sm text-slate-600">Se liquida y se imprime. El desprendible no es documento de la DIAN.</p>

          <div className="flex items-center justify-center gap-3">
            <button type="button" className="btn-corporate-muted px-2" onClick={() => shiftMonth(-1)} aria-label="Mes anterior">
              <ChevronLeft className="h-5 w-5" />
            </button>
            <div className="text-center">
              <h2 className="text-2xl font-semibold text-slate-900 sm:text-3xl">
                {monthName} {year}
              </h2>
              <p className="text-sm text-slate-500">{run?.status === 'cerrada' ? 'Cerrado' : 'Abierto'}</p>
            </div>
            <button type="button" className="btn-corporate-muted px-2" onClick={() => shiftMonth(1)} aria-label="Mes siguiente">
              <ChevronRight className="h-5 w-5" />
            </button>
          </div>

          {runQuery.isLoading && <p className="text-center text-sm text-slate-500">Abriendo el mes...</p>}

          {run && (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Stat label="Personas" value={String(run.people_count)} />
              <Stat label="Neto del mes" value={money(run.neto_total || 0)} />
              <Stat label="Primera quincena" value={money(run.primera_total || 0)} />
              <Stat label="Segunda quincena" value={money(run.segunda_total || 0)} />
            </div>
          )}

          {run && run.people_count > 0 && (
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="section-card p-5">
                <h3 className="text-base font-semibold text-slate-900">PILA del CDA</h3>
                <p className="mb-3 text-sm text-slate-500">Aporte del empleador de este mes. No se descuenta del trabajador.</p>
                <MoneyRow label="Pensión 12%" value={run.pila_pension || 0} />
                <MoneyRow label="ARL" value={run.pila_arl || 0} />
                <MoneyRow label="Caja 4%" value={run.pila_caja || 0} />
                <MoneyRow label="Salud 8,5%" value={run.pila_salud || 0} />
                <MoneyRow label="SENA 2%" value={run.pila_sena || 0} />
                <MoneyRow label="ICBF 3%" value={run.pila_icbf || 0} />
                <div className="mt-2 border-t border-slate-200 pt-2">
                  <MoneyRow label="Total PILA" value={run.pila_amount || 0} />
                </div>
                {run.exonerado_parafiscales && (
                  <p className="mt-3 text-sm text-slate-500">
                    Este mes el CDA está exonerado de salud, SENA e ICBF: ningún salario llega a 10 mínimos.
                  </p>
                )}
              </div>
              <div className="section-card p-5">
                <h3 className="text-base font-semibold text-slate-900">Prestaciones causadas</h3>
                <p className="mb-3 text-sm text-slate-500">Se van acumulando. Todavía no se pagan.</p>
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
              return (
                <article key={slip.id} className="section-card overflow-hidden">
                  <button
                    type="button"
                    className="flex w-full items-center gap-3 p-4 text-left"
                    onClick={() => togglePerson(slip)}
                    aria-expanded={expanded}
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-base font-semibold text-slate-900">{slip.employee_name}</p>
                      <p className="truncate text-sm text-slate-500">
                        {slip.document_type || 'CC'} {slip.document_number}
                        {slip.cargo ? ` · ${slip.cargo}` : ''}
                        {` · ${slip.pay_period === 'quincena' ? 'Quincenal' : 'Mensual'}`}
                      </p>
                    </div>
                    <span className={`hidden rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ring-1 sm:inline ${statusClass(slip.status)}`}>
                      {STATUS_LABEL[slip.status] || slip.status}
                    </span>
                    <span className="text-right">
                      <span className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500">Neto</span>
                      <span className="block text-lg font-semibold tabular-nums text-slate-900">{money(slip.neto)}</span>
                    </span>
                    <ChevronDown className={`h-5 w-5 shrink-0 text-slate-400 transition ${expanded ? 'rotate-180' : ''}`} />
                  </button>

                  {expanded && (
                    <div className="space-y-5 border-t border-slate-100 px-4 pb-4 pt-4">
                      <div className="grid gap-6 md:grid-cols-3">
                        <div>
                          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Devengado</p>
                          <MoneyRow label="Sueldo" value={slip.sueldo} />
                          <MoneyRow label="Auxilio" value={slip.auxilio} hideZero />
                          <MoneyRow label="Extra diurna" value={slip.extra_diurna_pago} hideZero />
                          <MoneyRow label="Extra nocturna" value={slip.extra_nocturna_pago} hideZero />
                          <MoneyRow label="Domingo o festivo" value={slip.extra_domingo_pago} hideZero />
                          <MoneyRow label="Incapacidad" value={slip.incapacidad} hideZero />
                          <div className="mt-2 border-t border-slate-200 pt-2">
                            <MoneyRow label="Total" value={slip.devengado} />
                          </div>
                        </div>
                        <div>
                          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Deducciones</p>
                          <MoneyRow label="Salud 4%" value={slip.salud} />
                          <MoneyRow label="Pensión 4%" value={slip.pension} />
                          <MoneyRow label="Solidaridad" value={slip.solidaridad} hideZero />
                          <MoneyRow label="Préstamo" value={slip.loan} hideZero />
                          <MoneyRow label="Libranza" value={slip.libranza} hideZero />
                          <div className="mt-2 border-t border-slate-200 pt-2">
                            <MoneyRow label="Total" value={slip.deducido} />
                          </div>
                        </div>
                        <div>
                          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">A pagar</p>
                          {slip.pay_period === 'quincena' && (
                            <>
                              <MoneyRow label="Primera quincena" value={slip.primera_quincena} />
                              <MoneyRow label="Segunda quincena" value={slip.segunda_quincena} />
                            </>
                          )}
                          <MoneyRow label="Neto del mes" value={slip.neto} />
                          <p className="mt-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Causado</p>
                          <MoneyRow label="Prima" value={slip.prima_causada || 0} />
                          <MoneyRow label="Cesantías" value={slip.cesantias_causadas || 0} />
                          <MoneyRow
                            label={`Vacaciones · ${daysLabel(slip.vacaciones_dias || 0)} d`}
                            value={slip.vacaciones_causadas || 0}
                          />
                        </div>
                      </div>

                      <div>
                        <p className="mb-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Novedad del mes</p>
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
                                disabled={!open}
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

                      <div className="flex flex-wrap gap-2">
                        {open && (
                          <button
                            type="button"
                            className="btn-corporate-primary"
                            disabled={patchSlip.isLoading}
                            onClick={() => saveNovedad(slip)}
                          >
                            {patchSlip.isLoading ? 'Guardando...' : 'Guardar novedad'}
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
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
            {run && run.slips.length === 0 && (
              <div className="section-card p-6 text-sm text-slate-500">
                No hay personas en este mes. Cree la ficha en Trabajadores con fecha de ingreso.
              </div>
            )}
          </div>

          {run && run.people_count > 0 && (
            <div className="pt-2">
              {open ? (
                <button
                  type="button"
                  className="btn-corporate-primary w-full py-3"
                  disabled={closeRun.isLoading}
                  onClick={() => {
                    if (window.confirm('¿Cerrar este mes? En modo manual no se envía a la DIAN.')) closeRun.mutate();
                  }}
                >
                  {closeRun.isLoading ? 'Cerrando...' : `Cerrar ${monthName.toLowerCase()}`}
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-corporate-muted w-full py-3"
                  disabled={reopenRun.isLoading}
                  onClick={() => reopenRun.mutate()}
                >
                  {reopenRun.isLoading ? 'Reabriendo...' : 'Reabrir mes'}
                </button>
              )}
            </div>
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
    </Layout>
  );
}
