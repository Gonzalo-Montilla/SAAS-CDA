import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import Layout from '../components/Layout';
import LoadingSpinner from '../components/LoadingSpinner';
import { tarifasApi } from '../api/tarifas';
import type { Tarifa } from '../types';
import { 
  DollarSign,
  Shield,
  Plus,
  FileText,
  Calendar,
  Car,
  Banknote,
  CheckCircle2,
  XCircle,
  Edit,
  Trash2,
  AlertTriangle,
  Save,
  Bike
} from 'lucide-react';
import { formatCurrency, formatCOP } from '../utils/formatNumber';
import { formatDateShort } from '../utils/formatDate';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { isGerente } from '../utils/roles';
import type { Usuario } from '../types';

function parsePositiveInt(value: string): number {
  const parsed = parseInt(value, 10);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
}

/** Vacío en pantalla cuando es 0 para no tener que borrar el cero al escribir. */
function parseTerceroInput(value: string): number {
  const t = value.trim();
  if (t === '') return 0;
  return parsePositiveInt(t);
}

/** La API manda los montos como texto ("142726.00"). Sumarlos con + los pega, no los suma. */
function moneyNumber(value: unknown): number {
  if (typeof value === 'number') return Number.isFinite(value) ? value : 0;
  if (typeof value === 'string') {
    const n = Number(value.trim().replace(',', '.'));
    return Number.isFinite(n) ? n : 0;
  }
  return 0;
}

function fechaInput(value: string | undefined | null): string {
  if (!value) return '';
  return String(value).slice(0, 10);
}

/** 01/01 y 31/12 del mismo año. Un rango de varios años no entra aquí. */
function esAnioCalendario(inicio: string, fin: string): boolean {
  return (
    /^\d{4}-01-01$/.test(inicio) &&
    /^\d{4}-12-31$/.test(fin) &&
    inicio.slice(0, 4) === fin.slice(0, 4)
  );
}

function apiErrorText(error: any, fallback: string): string {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item.msg === 'string') return item.msg;
        return '';
      })
      .filter(Boolean);
    if (parts.length) return parts.join(' ');
  }
  return fallback;
}

/**
 * Evita cambios accidentales con la rueda del mouse en inputs numéricos.
 * Se desenfoca el campo para que el scroll siga desplazando la pantalla.
 */
function preventNumberWheelChange(e: React.WheelEvent<HTMLInputElement>): void {
  e.currentTarget.blur();
}

export default function TarifasPage() {
  const { user } = useAuth();
  const tenantUser = user && 'tenant_id' in user ? (user as Usuario) : null;
  const [vistaActual, setVistaActual] = useState<'tarifas' | 'comisiones'>('tarifas');
  const [anoSeleccionado, setAnoSeleccionado] = useState(new Date().getFullYear());
  const [mostrarModalCrear, setMostrarModalCrear] = useState(false);
  const [tarifaEditar, setTarifaEditar] = useState<Tarifa | null>(null);
  const [alcance, setAlcance] = useState<'catalogo' | 'sede'>('catalogo');
  const sedes = tenantUser?.sucursales || [];
  const multiSede = sedes.length > 1;
  const sedeActivaNombre =
    sedes.find((s) => s.id === tenantUser?.active_sucursal_id)?.nombre || 'sede activa';
  const sucursalFiltro =
    multiSede && alcance === 'sede' ? tenantUser?.active_sucursal_id || undefined : undefined;
  const puedeCatalogo = isGerente(tenantUser?.rol) || tenantUser?.rol === 'contador';

  return (
    <Layout title="Gestión de Tarifas">
      <section className="module-hero">
        <p className="module-hero-title flex items-center gap-2">
          <DollarSign className="w-5 h-5 text-slate-600" />
          Gestión de tarifas y comisiones
        </p>
        <p className="module-hero-subtitle">
          Configura tarifas RTM y comisiones SOAT por vigencia con consistencia operativa.
        </p>
        <p className="mt-3 text-sm text-slate-600 max-w-3xl leading-relaxed">
          {multiSede ? (
            <>
              <span className="font-medium text-slate-800">Catálogo del CDA</span> aplica a todas las
              sedes. Si una sede necesita precio distinto, usa la pestaña de esa sede (override).
              Sin override, cobra el catálogo.
            </>
          ) : (
            <>
              <span className="font-medium text-slate-800">Alcance por CDA:</span> el listado es el
              catálogo único del NIT. Con una sola sede no hay tarifas distintas por local.
            </>
          )}
        </p>
        {multiSede && (
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setAlcance('catalogo')}
              className={`module-tab ${alcance === 'catalogo' ? 'module-tab-active' : ''}`}
            >
              Catálogo del CDA
            </button>
            <button
              type="button"
              onClick={() => setAlcance('sede')}
              className={`module-tab ${alcance === 'sede' ? 'module-tab-active' : ''}`}
            >
              Esta sede ({sedeActivaNombre})
            </button>
          </div>
        )}
      </section>

      {/* Navegación */}
      <section className="module-tabs mb-6">
        <div className="flex flex-wrap gap-2">
        <button
          onClick={() => setVistaActual('tarifas')}
          className={`module-tab inline-flex items-center gap-2 ${
            vistaActual === 'tarifas' ? 'module-tab-active' : ''
          }`}
        >
          <DollarSign className="w-5 h-5" />
          Tarifas RTM
        </button>
        <button
          onClick={() => setVistaActual('comisiones')}
          className={`module-tab inline-flex items-center gap-2 ${
            vistaActual === 'comisiones' ? 'module-tab-active' : ''
          }`}
        >
          <Shield className="w-5 h-5" />
          Comisiones SOAT
        </button>
        </div>
      </section>

      {/* Contenido */}
      {vistaActual === 'tarifas' ? (
        <TarifasRTM
          anoSeleccionado={anoSeleccionado}
          setAnoSeleccionado={setAnoSeleccionado}
          mostrarModalCrear={mostrarModalCrear}
          setMostrarModalCrear={setMostrarModalCrear}
          tarifaEditar={tarifaEditar}
          setTarifaEditar={setTarifaEditar}
          sucursalId={sucursalFiltro}
          puedeEscribir={alcance === 'sede' || puedeCatalogo}
        />
      ) : (
        <ComisionesSOAT sucursalId={sucursalFiltro} puedeEscribir={alcance === 'sede' || puedeCatalogo} />
      )}
    </Layout>
  );
}

// Componente de Tarifas RTM
function TarifasRTM({
  anoSeleccionado,
  setAnoSeleccionado,
  mostrarModalCrear,
  setMostrarModalCrear,
  tarifaEditar,
  setTarifaEditar,
  sucursalId,
  puedeEscribir,
}: {
  anoSeleccionado: number;
  setAnoSeleccionado: (ano: number) => void;
  mostrarModalCrear: boolean;
  setMostrarModalCrear: (show: boolean) => void;
  tarifaEditar: Tarifa | null;
  setTarifaEditar: (tarifa: Tarifa | null) => void;
  sucursalId?: string;
  puedeEscribir: boolean;
}) {
  // Obtener todas las tarifas
  const { data: todasTarifas, isLoading } = useQuery({
    queryKey: ['tarifas-todas', sucursalId || 'catalogo'],
    queryFn: () => tarifasApi.listar(sucursalId),
  });

  // Filtrar por año seleccionado
  const tarifasDelAno = todasTarifas?.filter(t => t.ano_vigencia === anoSeleccionado) || [];

  // Obtener años disponibles
  const anosDisponibles = Array.from(
    new Set(todasTarifas?.map(t => t.ano_vigencia) || [])
  ).sort((a, b) => b - a);

  if (isLoading) {
    return <LoadingSpinner message="Cargando tarifas RTM..." />;
  }

  return (
    <div>
      {/* Header */}
      <div className="flex justify-between items-center mb-6">
        <div className="flex items-center gap-4">
          <h2 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <DollarSign className="w-7 h-7" />
            Tarifas RTM
          </h2>
          
          {/* Selector de Año */}
          <select
            value={anoSeleccionado}
            onChange={(e) => setAnoSeleccionado(parseInt(e.target.value))}
            className="input-corporate max-w-[130px] py-2"
          >
            {anosDisponibles.map(ano => (
              <option key={ano} value={ano}>{ano}</option>
            ))}
            {/* Agregar años futuros (actual + 3 años) si no existen en la DB */}
            {[0, 1, 2, 3].map(offset => {
              const anoFuturo = new Date().getFullYear() + offset;
              if (!anosDisponibles.includes(anoFuturo)) {
                return <option key={anoFuturo} value={anoFuturo}>{anoFuturo}</option>;
              }
              return null;
            })}
          </select>
        </div>

        {puedeEscribir && (
        <button
          onClick={() => setMostrarModalCrear(true)}
          className="btn-corporate-primary px-4 inline-flex items-center gap-2"
        >
          <Plus className="w-5 h-5" />
          Nueva Tarifa
        </button>
        )}
      </div>

      {/* Tabla de Tarifas */}
      {tarifasDelAno.length === 0 ? (
        <div className="section-card p-6 text-center py-12">
          <div className="flex justify-center mb-4">
            <FileText className="w-16 h-16 text-slate-400" />
          </div>
          <h3 className="text-xl font-bold text-slate-900 mb-2">
            No hay tarifas para {anoSeleccionado}
          </h3>
          <p className="text-slate-600 mb-4">
            Crea la primera tarifa para este año
          </p>
          {puedeEscribir && (
          <button
            onClick={() => setMostrarModalCrear(true)}
            className="btn-primary-solid inline-flex items-center gap-2"
          >
            <Plus className="w-5 h-5" />
            Crear Tarifa
          </button>
          )}
        </div>
      ) : (
        <div className="section-card p-5 sm:p-6">
          <div className="table-shell">
          <table className="table-enterprise">
            <thead>
              <tr>
                <th className="pl-3 text-left">Tipo</th>
                <th className="pl-3 text-left">Antigüedad</th>
                <th className="pl-3 text-right">RTM</th>
                <th className="pl-3 text-right">Terceros</th>
                <th className="pl-3 text-right">Total Cliente</th>
                <th className="pl-3 text-center">Vigencia</th>
                <th className="pl-3 text-center">Estado</th>
                <th className="pl-3 text-center">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {[...tarifasDelAno]
                .sort((a, b) => {
                  const tipoA = String(a.tipo_vehiculo || '');
                  const tipoB = String(b.tipo_vehiculo || '');
                  if (tipoA !== tipoB) return tipoA.localeCompare(tipoB);
                  return Number(a.antiguedad_min) - Number(b.antiguedad_min);
                })
                .map((tarifa) => {
                  // Etiqueta legible para tipo de vehículo
                  const tipoLabel = {
                    moto: 'Moto',
                    liviano_particular: 'Liviano Particular',
                    liviano_publico: 'Liviano Público',
                    pesado_particular: 'Pesado Particular',
                    pesado_publico: 'Pesado Público',
                    motocarro_particular: 'Motocarro Particular',
                    motocarro_publico: 'Motocarro Público',
                    pruebas_auditoria: 'Pruebas de Auditoría',
                  }[tarifa.tipo_vehiculo] || tarifa.tipo_vehiculo;

                  return (
                  <tr key={tarifa.id}>
                    <td className="pl-3">
                      <span className="text-xs font-semibold text-slate-600 px-2 py-1 bg-slate-100 rounded">
                        {tipoLabel}
                      </span>
                    </td>
                    <td className="pl-3">
                      <span className="font-semibold">
                        {tarifa.antiguedad_min} - {tarifa.antiguedad_max || '∞'} años
                      </span>
                    </td>
                    <td className="pl-3 text-right font-semibold text-slate-900">
                      {formatCOP(tarifa.valor_rtm)}
                    </td>
                    <td className="pl-3 text-right font-semibold text-slate-600">
                      {formatCOP(tarifa.valor_terceros)}
                    </td>
                    <td className="pl-3 text-right font-bold text-secondary-700 text-lg">
                      {formatCOP(tarifa.valor_total)}
                    </td>
                    <td className="pl-3 text-center text-sm text-slate-600">
                      {formatDateShort(tarifa.vigencia_inicio)}
                      <br />
                      {formatDateShort(tarifa.vigencia_fin)}
                    </td>
                    <td className="pl-3 text-center">
                      <span
                        className={`px-3 py-1 rounded-full text-xs font-bold inline-flex items-center gap-1 ${
                          tarifa.activa
                            ? 'bg-green-100 text-green-800'
                            : 'bg-gray-100 text-gray-600'
                        }`}
                      >
                        {tarifa.activa ? (
                          <>
                            <CheckCircle2 className="w-3 h-3" />
                            Activa
                          </>
                        ) : (
                          <>
                            <XCircle className="w-3 h-3" />
                            Inactiva
                          </>
                        )}
                      </span>
                    </td>
                    <td className="pl-3 text-center">
                      {puedeEscribir ? (
                      <button
                        onClick={() => setTarifaEditar(tarifa)}
                        className="btn-chip px-3 py-1 inline-flex items-center gap-1"
                      >
                        <Edit className="w-4 h-4" />
                        Editar
                      </button>
                      ) : null}
                    </td>
                  </tr>
                  );
                })}
            </tbody>
          </table>
          </div>
        </div>
      )}

      {/* Modales */}
      {mostrarModalCrear && (
        <ModalTarifa
          onClose={() => setMostrarModalCrear(false)}
          anoInicial={anoSeleccionado}
          sucursalId={sucursalId}
        />
      )}

      {tarifaEditar && (
        <ModalEditarTarifa
          tarifa={tarifaEditar}
          onClose={() => setTarifaEditar(null)}
        />
      )}
    </div>
  );
}

// Modal para crear tarifa
function ModalTarifa({
  onClose,
  anoInicial,
  sucursalId,
}: {
  onClose: () => void;
  anoInicial: number;
  sucursalId?: string;
}) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [formError, setFormError] = useState('');
  const [formData, setFormData] = useState({
    ano_vigencia: anoInicial,
    vigencia_inicio: `${anoInicial}-01-01`,
    vigencia_fin: `${anoInicial}-12-31`,
    tipo_vehiculo: 'liviano_particular',
    antiguedad_min: 0,
    antiguedad_max: 5,
    valor_rtm: 70000,
    valor_terceros_runt: 0,
    valor_terceros_sicov: 0,
    valor_terceros_bancarizacion: 0,
    valor_terceros_ansv: 0,
  });

  const crearMutation = useMutation({
    mutationFn: tarifasApi.crear,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tarifas-todas'] });
      showToast('success', 'Tarifa creada', 'La tarifa RTM fue creada exitosamente.');
      onClose();
    },
    onError: (error: any) => {
      showToast(
        'error',
        'Error al crear tarifa',
        apiErrorText(error, 'No fue posible crear la tarifa. Intenta nuevamente.')
      );
    },
  });

  const sumaTerceros =
    formData.valor_terceros_runt +
    formData.valor_terceros_sicov +
    formData.valor_terceros_bancarizacion +
    formData.valor_terceros_ansv;
  const totalCliente = formData.valor_rtm + sumaTerceros;
  const esPruebasAuditoria = formData.tipo_vehiculo === 'pruebas_auditoria';

  const validateForm = (): string | null => {
    if (formData.antiguedad_max < formData.antiguedad_min) {
      return 'La antigüedad máxima no puede ser menor que la mínima.';
    }
    if (new Date(formData.vigencia_inicio) > new Date(formData.vigencia_fin)) {
      return 'La fecha de inicio de vigencia no puede ser mayor a la fecha fin.';
    }
    if (esPruebasAuditoria) {
      if (formData.valor_rtm !== 0 || sumaTerceros !== 0) {
        return 'Para "Pruebas de Auditoría" el RTM y terceros deben quedar en 0.';
      }
      return null;
    }
    if (formData.valor_rtm <= 0 || sumaTerceros <= 0) {
      return 'El RTM y la suma de terceros (RUNT+SICOV+Bancarización+ANSV) deben ser mayores a cero.';
    }
    return null;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError('');
    const validationError = validateForm();
    if (validationError) {
      setFormError(validationError);
      return;
    }
    crearMutation.mutate({
      ano_vigencia: formData.ano_vigencia,
      vigencia_inicio: formData.vigencia_inicio,
      vigencia_fin: formData.vigencia_fin,
      tipo_vehiculo: formData.tipo_vehiculo,
      antiguedad_min: formData.antiguedad_min,
      antiguedad_max: formData.antiguedad_max,
      valor_rtm: formData.valor_rtm,
      valor_terceros_runt: formData.valor_terceros_runt,
      valor_terceros_sicov: formData.valor_terceros_sicov,
      valor_terceros_bancarizacion: formData.valor_terceros_bancarizacion,
      valor_terceros_ansv: formData.valor_terceros_ansv,
      sucursal_id: sucursalId || null,
    });
  };

  return (
    <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="modal-panel max-w-2xl w-full">
        <div className="p-6">
          {/* Header */}
          <div className="modal-header-sticky -mx-6 px-6 pt-1 pb-4 flex justify-between items-start mb-6 border-b border-slate-200">
            <div>
              <h3 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
                <Plus className="w-7 h-7" />
                Nueva Tarifa RTM
              </h3>
              <p className="text-sm text-slate-600 mt-1">Configura la tarifa para un rango de antigüedad</p>
            </div>
            <button onClick={onClose} className="modal-close-btn inline-flex items-center justify-center text-2xl">
              <span aria-hidden>×</span>
            </button>
          </div>

          {formError && (
            <div className="bg-amber-50 border-2 border-amber-200 rounded-lg p-4 mb-6">
              <p className="text-amber-800 font-semibold text-center flex items-center justify-center gap-2">
                <AlertTriangle className="w-5 h-5" />
                {formError}
              </p>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-6">
            {/* Año de Vigencia */}
            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                <Calendar className="w-4 h-4" />
                Año de Vigencia
              </label>
              <input
                type="number"
                value={formData.ano_vigencia}
                onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, ano_vigencia: parsePositiveInt(e.target.value) });
                  }}
                className="input-corporate"
                required
                min={new Date().getFullYear()}
              />
            </div>

            {/* Tipo de Vehículo */}
            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                <Car className="w-4 h-4" />
                Tipo de Vehículo
              </label>
              <select
                value={formData.tipo_vehiculo}
                onChange={(e) => {
                  const selected = e.target.value;
                  setFormData((prev) => ({
                    ...prev,
                    tipo_vehiculo: selected,
                    ...(selected === 'pruebas_auditoria'
                      ? {
                          valor_rtm: 0,
                          valor_terceros_runt: 0,
                          valor_terceros_sicov: 0,
                          valor_terceros_bancarizacion: 0,
                          valor_terceros_ansv: 0,
                        }
                      : {}),
                  }));
                }}
                className="input-corporate"
                required
              >
                <option value="moto">Motocicleta</option>
                <option value="liviano_particular">Liviano Particular</option>
                <option value="liviano_publico">Liviano Público</option>
                <option value="pesado_particular">Pesado Particular</option>
                <option value="pesado_publico">Pesado Público</option>
                <option value="motocarro_particular">Motocarro Particular</option>
                <option value="motocarro_publico">Motocarro Público</option>
                <option value="pruebas_auditoria">Pruebas de Auditoría</option>
              </select>
            </div>

            {/* Vigencias */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">
                  Inicio Vigencia
                </label>
                <input
                  type="date"
                  value={formData.vigencia_inicio}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, vigencia_inicio: e.target.value });
                  }}
                  className="input-corporate"
                  required
                />
              </div>
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">
                  Fin Vigencia
                </label>
                <input
                  type="date"
                  value={formData.vigencia_fin}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, vigencia_fin: e.target.value });
                  }}
                  className="input-corporate"
                  required
                />
              </div>
            </div>

            {/* Antigüedad */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                  <Car className="w-4 h-4" />
                  Antigüedad Mínima (años)
                </label>
                <input
                  type="number"
                  value={formData.antiguedad_min}
                  onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    setFormError('');
                    const nuevoMin = parsePositiveInt(e.target.value);
                    setFormData((prev) => ({
                      ...prev,
                      antiguedad_min: nuevoMin,
                      antiguedad_max: Math.max(prev.antiguedad_max, nuevoMin),
                    }));
                  }}
                  className="input-corporate"
                  required
                  min={0}
                />
              </div>
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">
                  Antigüedad Máxima (años)
                </label>
                <input
                  type="number"
                  value={formData.antiguedad_max}
                  onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, antiguedad_max: parsePositiveInt(e.target.value) });
                  }}
                  className="input-corporate"
                  required
                  min={formData.antiguedad_min}
                />
                <p className="text-xs text-gray-500 mt-1">
                  Deja vacío o pon un número muy alto para "en adelante"
                </p>
              </div>
            </div>

            {/* Valores */}
            <div className="bg-slate-50 rounded-lg p-4 space-y-4 border border-slate-200">
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                  <DollarSign className="w-4 h-4" />
                  Valor RTM (CDA)
                </label>
                <input
                  type="number"
                  value={formData.valor_rtm === 0 ? '' : formData.valor_rtm}
                  onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, valor_rtm: parseTerceroInput(e.target.value) });
                  }}
                  className="input-corporate"
                  step="any"
                  min={0}
                  placeholder="0"
                />
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold text-slate-700">
                  Terceros (suma = valor global; en factura va discriminado por ítem, sin IVA)
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {(
                    [
                      ['valor_terceros_runt', 'RUNT'] as const,
                      ['valor_terceros_sicov', 'SICOV'] as const,
                      ['valor_terceros_bancarizacion', 'Bancarización'] as const,
                      ['valor_terceros_ansv', 'ANSV'] as const,
                    ] as const
                  ).map(([key, label]) => (
                    <div key={key}>
                      <label className="block text-xs font-bold text-gray-800 mb-1">{label}</label>
                      <input
                        type="number"
                        value={formData[key] === 0 ? '' : formData[key]}
                        onWheel={preventNumberWheelChange}
                        onChange={(e) => {
                          setFormError('');
                          setFormData({ ...formData, [key]: parseTerceroInput(e.target.value) });
                        }}
                        className="input-corporate"
                        step="any"
                        min={0}
                        placeholder="0"
                      />
                    </div>
                  ))}
                </div>
                <p className="text-sm font-semibold text-slate-600">
                  Total terceros: {formatCOP(sumaTerceros)}
                </p>
              </div>

              <div className="pt-4 border-t-2 border-slate-300">
                <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                  <Banknote className="w-4 h-4" />
                  Valor Total (Cliente Paga)
                </label>
                <div
                  className="input-corporate text-2xl font-bold bg-slate-100 text-slate-900 cursor-default select-none"
                  aria-readonly="true"
                >
                  {formatCurrency(totalCliente)}
                </div>
                <p className="text-xs text-green-700 mt-1 flex items-center gap-1">
                  <CheckCircle2 className="w-3 h-3" />
                  RTM + terceros. Este es el precio que verá el cliente.
                </p>
              </div>
            </div>

            {/* Botones */}
            <div className="modal-footer-sticky -mx-6 px-6 flex gap-4">
              <button
                type="button"
                onClick={onClose}
                className="flex-1 btn-corporate-muted"
                disabled={crearMutation.isLoading}
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={crearMutation.isLoading}
                className="flex-1 btn-success-solid disabled:opacity-50 inline-flex items-center justify-center gap-2"
              >
                {crearMutation.isLoading ? (
                  'Creando...'
                ) : (
                  <>
                    <CheckCircle2 className="w-5 h-5" />
                    Crear Tarifa
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

// Modal para editar tarifa
function ModalEditarTarifa({ tarifa, onClose }: { tarifa: Tarifa; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [formError, setFormError] = useState('');
  const [formData, setFormData] = useState({
    ano_vigencia: tarifa.ano_vigencia,
    vigencia_inicio: fechaInput(tarifa.vigencia_inicio),
    vigencia_fin: fechaInput(tarifa.vigencia_fin),
    antiguedad_min: tarifa.antiguedad_min ?? 0,
    antiguedad_max: tarifa.antiguedad_max ?? null as number | null,
    valor_rtm: moneyNumber(tarifa.valor_rtm),
    valor_terceros_runt: moneyNumber(tarifa.valor_terceros_runt),
    valor_terceros_sicov: moneyNumber(tarifa.valor_terceros_sicov),
    valor_terceros_bancarizacion: moneyNumber(tarifa.valor_terceros_bancarizacion),
    valor_terceros_ansv: moneyNumber(tarifa.valor_terceros_ansv),
    activa: tarifa.activa,
  });

  const editarMutation = useMutation({
    mutationFn: (data: Record<string, unknown>) => tarifasApi.actualizar(tarifa.id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tarifas-todas'] });
      showToast('success', 'Tarifa actualizada', 'La tarifa RTM se actualizó correctamente.');
      onClose();
    },
    onError: (error: any) => {
      showToast(
        'error',
        'Error al actualizar tarifa',
        apiErrorText(error, 'No fue posible actualizar la tarifa. Intenta nuevamente.')
      );
    },
  });

  const sumaTerceros =
    formData.valor_terceros_runt +
    formData.valor_terceros_sicov +
    formData.valor_terceros_bancarizacion +
    formData.valor_terceros_ansv;
  const totalCliente = formData.valor_rtm + sumaTerceros;
  const dineroOriginal = {
    valor_rtm: moneyNumber(tarifa.valor_rtm),
    valor_terceros_runt: moneyNumber(tarifa.valor_terceros_runt),
    valor_terceros_sicov: moneyNumber(tarifa.valor_terceros_sicov),
    valor_terceros_bancarizacion: moneyNumber(tarifa.valor_terceros_bancarizacion),
    valor_terceros_ansv: moneyNumber(tarifa.valor_terceros_ansv),
  };
  const sumaTercerosOriginal =
    dineroOriginal.valor_terceros_runt +
    dineroOriginal.valor_terceros_sicov +
    dineroOriginal.valor_terceros_bancarizacion +
    dineroOriginal.valor_terceros_ansv;
  const esPruebasAuditoria = tarifa.tipo_vehiculo === 'pruebas_auditoria';
  const dineroCambio =
    formData.valor_rtm !== dineroOriginal.valor_rtm ||
    formData.valor_terceros_runt !== dineroOriginal.valor_terceros_runt ||
    formData.valor_terceros_sicov !== dineroOriginal.valor_terceros_sicov ||
    formData.valor_terceros_bancarizacion !== dineroOriginal.valor_terceros_bancarizacion ||
    formData.valor_terceros_ansv !== dineroOriginal.valor_terceros_ansv;
  const maxOriginal = tarifa.antiguedad_max ?? null;

  const validateForm = (): string | null => {
    if (formData.ano_vigencia < 1980 || formData.ano_vigencia > 2050) {
      return 'El año de vigencia tiene que estar entre 1980 y 2050.';
    }
    if (!formData.vigencia_inicio || !formData.vigencia_fin) {
      return 'Indica el inicio y el fin de la vigencia.';
    }
    if (formData.vigencia_fin <= formData.vigencia_inicio) {
      return 'La fecha fin de vigencia tiene que ser posterior a la fecha de inicio.';
    }
    if (formData.antiguedad_max != null && formData.antiguedad_max < formData.antiguedad_min) {
      return 'La antigüedad máxima no puede ser menor que la mínima.';
    }
    if (!dineroCambio) return null;
    if (esPruebasAuditoria) {
      if (formData.valor_rtm !== 0 || sumaTerceros !== 0) {
        return 'Para "Pruebas de Auditoría" el RTM y terceros deben quedar en 0.';
      }
      return null;
    }
    if (formData.valor_rtm <= 0 || sumaTerceros <= 0) {
      return 'El RTM y la suma de terceros deben ser mayores a cero.';
    }
    return null;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError('');
    const validationError = validateForm();
    if (validationError) {
      setFormError(validationError);
      return;
    }

    const payload: Record<string, unknown> = {};
    if (formData.ano_vigencia !== tarifa.ano_vigencia) payload.ano_vigencia = formData.ano_vigencia;
    if (formData.vigencia_inicio !== fechaInput(tarifa.vigencia_inicio)) {
      payload.vigencia_inicio = formData.vigencia_inicio;
    }
    if (formData.vigencia_fin !== fechaInput(tarifa.vigencia_fin)) {
      payload.vigencia_fin = formData.vigencia_fin;
    }
    if (formData.antiguedad_min !== (tarifa.antiguedad_min ?? 0)) {
      payload.antiguedad_min = formData.antiguedad_min;
    }
    if (formData.antiguedad_max !== maxOriginal) payload.antiguedad_max = formData.antiguedad_max;
    if (formData.activa !== tarifa.activa) payload.activa = formData.activa;
    if (dineroCambio) {
      payload.valor_rtm = formData.valor_rtm;
      payload.valor_terceros_runt = formData.valor_terceros_runt;
      payload.valor_terceros_sicov = formData.valor_terceros_sicov;
      payload.valor_terceros_bancarizacion = formData.valor_terceros_bancarizacion;
      payload.valor_terceros_ansv = formData.valor_terceros_ansv;
    }

    if (Object.keys(payload).length === 0) {
      onClose();
      return;
    }

    const cambiosCriticos: string[] = [];
    if (payload.ano_vigencia != null) {
      cambiosCriticos.push(`Año del listado: ${tarifa.ano_vigencia} -> ${formData.ano_vigencia}`);
    }
    if (payload.vigencia_inicio || payload.vigencia_fin) {
      cambiosCriticos.push(
        `Vigencia: ${fechaInput(tarifa.vigencia_inicio)} a ${fechaInput(tarifa.vigencia_fin)} -> ${formData.vigencia_inicio} a ${formData.vigencia_fin}`
      );
    }
    if (payload.antiguedad_min != null || 'antiguedad_max' in payload) {
      const maxTxt = (max: number | null) => (max == null ? '∞' : String(max));
      cambiosCriticos.push(
        `Antigüedad: ${tarifa.antiguedad_min ?? 0}-${maxTxt(maxOriginal)} -> ${formData.antiguedad_min}-${maxTxt(formData.antiguedad_max)} años`
      );
    }
    if (dineroCambio) {
      cambiosCriticos.push(`RTM: ${formatCOP(dineroOriginal.valor_rtm)} -> ${formatCOP(formData.valor_rtm)}`);
      cambiosCriticos.push(`Terceros: ${formatCOP(sumaTercerosOriginal)} -> ${formatCOP(sumaTerceros)}`);
      cambiosCriticos.push(
        `Total cliente: ${formatCOP(dineroOriginal.valor_rtm + sumaTercerosOriginal)} -> ${formatCOP(totalCliente)}`
      );
    }
    if (formData.activa !== tarifa.activa) {
      cambiosCriticos.push(`Estado: ${tarifa.activa ? 'Activa' : 'Inactiva'} -> ${formData.activa ? 'Activa' : 'Inactiva'}`);
    }

    if (cambiosCriticos.length > 0) {
      const resumen = cambiosCriticos.map((item) => `- ${item}`).join('\n');
      const confirmed = window.confirm(
        `Vas a aplicar cambios en la tarifa:\n\n${resumen}\n\nLos trámites ya registrados conservan el precio con el que entraron.\n\n¿Confirmas guardar estos cambios?`
      );
      if (!confirmed) return;
    }

    editarMutation.mutate(payload);
  };

  return (
    <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="modal-panel max-w-2xl w-full">
        <div className="p-6">
          <div className="modal-header-sticky -mx-6 px-6 pt-1 pb-4 flex justify-between items-start mb-6 border-b border-slate-200">
            <div>
              <h3 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
                <Edit className="w-7 h-7" />
                Editar Tarifa
              </h3>
              <p className="text-sm text-slate-600 mt-1">
                {tarifa.antiguedad_min} - {tarifa.antiguedad_max ?? '∞'} años ({tarifa.ano_vigencia})
              </p>
            </div>
            <button onClick={onClose} className="modal-close-btn inline-flex items-center justify-center text-2xl">
              <span aria-hidden>×</span>
            </button>
          </div>

          {formError && (
            <div className="bg-amber-50 border-2 border-amber-200 rounded-lg p-4 mb-6">
              <p className="text-amber-800 font-semibold text-center flex items-center justify-center gap-2">
                <AlertTriangle className="w-5 h-5" />
                {formError}
              </p>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                <Calendar className="w-4 h-4" />
                Año del listado
              </label>
              <input
                type="number"
                value={formData.ano_vigencia}
                onWheel={preventNumberWheelChange}
                onChange={(e) => {
                  setFormError('');
                  const ano = parsePositiveInt(e.target.value);
                  const anoListo = e.target.value.trim().length === 4 && ano >= 1980 && ano <= 2050;
                  setFormData((prev) => {
                    const moverFechas = anoListo && esAnioCalendario(prev.vigencia_inicio, prev.vigencia_fin);
                    return {
                      ...prev,
                      ano_vigencia: ano,
                      ...(moverFechas
                        ? { vigencia_inicio: `${ano}-01-01`, vigencia_fin: `${ano}-12-31` }
                        : {}),
                    };
                  });
                }}
                className="input-corporate"
                min={1980}
                max={2050}
                required
              />
              <p className="text-xs text-slate-500 mt-1">
                El año ordena esta lista. Si la vigencia es el año completo, las fechas se corren con él. Si el rango abarca varios años, las fechas se quedan.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">Inicio vigencia</label>
                <input
                  type="date"
                  value={formData.vigencia_inicio}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, vigencia_inicio: e.target.value });
                  }}
                  className="input-corporate"
                  required
                />
              </div>
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">Fin vigencia</label>
                <input
                  type="date"
                  value={formData.vigencia_fin}
                  onChange={(e) => {
                    setFormError('');
                    setFormData({ ...formData, vigencia_fin: e.target.value });
                  }}
                  className="input-corporate"
                  required
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">Antigüedad mínima (años)</label>
                <input
                  type="number"
                  value={formData.antiguedad_min}
                  onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    setFormError('');
                    const nuevoMin = parsePositiveInt(e.target.value);
                    setFormData((prev) => ({
                      ...prev,
                      antiguedad_min: nuevoMin,
                      antiguedad_max:
                        prev.antiguedad_max != null && prev.antiguedad_max < nuevoMin
                          ? nuevoMin
                          : prev.antiguedad_max,
                    }));
                  }}
                  className="input-corporate"
                  min={0}
                  required
                />
              </div>
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">Antigüedad máxima (años)</label>
                <input
                  type="number"
                  value={formData.antiguedad_max ?? ''}
                  onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    setFormError('');
                    const raw = e.target.value.trim();
                    setFormData({
                      ...formData,
                      antiguedad_max: raw === '' ? null : parsePositiveInt(raw),
                    });
                  }}
                  className="input-corporate"
                  min={formData.antiguedad_min}
                  placeholder="Sin tope"
                  disabled={formData.antiguedad_max == null}
                />
                <label className="mt-2 flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={formData.antiguedad_max == null}
                    onChange={(e) => {
                      setFormError('');
                      setFormData({
                        ...formData,
                        antiguedad_max: e.target.checked ? null : Math.max(formData.antiguedad_min, 5),
                      });
                    }}
                    className="w-4 h-4"
                  />
                  Sin tope (en adelante)
                </label>
              </div>
            </div>

            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                <DollarSign className="w-4 h-4" />
                Valor RTM
              </label>
              <input
                type="number"
                value={formData.valor_rtm === 0 ? '' : formData.valor_rtm}
                onWheel={preventNumberWheelChange}
                onChange={(e) => {
                  setFormError('');
                  setFormData({ ...formData, valor_rtm: parseTerceroInput(e.target.value) });
                }}
                className="input-corporate"
                step="any"
                min={0}
                placeholder="0"
              />
            </div>

            <div className="space-y-3">
              <p className="text-xs font-semibold text-slate-700">
                Terceros (sin IVA en factura; suma = total terceros)
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {(
                  [
                    ['valor_terceros_runt', 'RUNT'] as const,
                    ['valor_terceros_sicov', 'SICOV'] as const,
                    ['valor_terceros_bancarizacion', 'Bancarización'] as const,
                    ['valor_terceros_ansv', 'ANSV'] as const,
                  ] as const
                ).map(([key, label]) => (
                  <div key={key}>
                    <label className="block text-xs font-bold text-gray-800 mb-1">{label}</label>
                    <input
                      type="number"
                      value={formData[key] === 0 ? '' : formData[key]}
                      onWheel={preventNumberWheelChange}
                      onChange={(e) => {
                        setFormError('');
                        setFormData({ ...formData, [key]: parseTerceroInput(e.target.value) });
                      }}
                      className="input-corporate"
                      step="any"
                      min={0}
                      placeholder="0"
                    />
                  </div>
                ))}
              </div>
              <p className="text-sm text-slate-600">Total terceros: {formatCOP(sumaTerceros)}</p>
            </div>

            <div className="pt-4 border-t-2 border-slate-300">
              <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                <Banknote className="w-4 h-4" />
                Valor Total (Cliente Paga)
              </label>
              <div
                className="input-corporate text-xl font-bold bg-slate-100 text-slate-900 cursor-default select-none"
                aria-readonly="true"
              >
                {formatCurrency(totalCliente)}
              </div>
              <p className="text-xs text-green-700 mt-1 flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" />
                RTM + terceros. Precio que verá el cliente.
              </p>
              {Math.abs(dineroOriginal.valor_rtm + sumaTercerosOriginal - moneyNumber(tarifa.valor_total)) > 1 && !dineroCambio && (
                <p className="text-xs text-amber-800 mt-2">
                  El desglose no suma el total guardado ({formatCOP(tarifa.valor_total)}).
                  Si solo desactivas o cambias el año, ese total no se toca.
                </p>
              )}
            </div>

            <div>
              <label className="flex items-center gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={formData.activa}
                  onChange={(e) => setFormData({ ...formData, activa: e.target.checked })}
                  className="w-5 h-5"
                />
                <span className="font-semibold text-slate-900 flex items-center gap-2">
                  {formData.activa ? (
                    <>
                      <CheckCircle2 className="w-4 h-4" />
                      Tarifa Activa
                    </>
                  ) : (
                    <>
                      <XCircle className="w-4 h-4" />
                      Tarifa Inactiva
                    </>
                  )}
                </span>
              </label>
            </div>

            <div className="modal-footer-sticky -mx-6 px-6 flex gap-4">
              <button
                type="button"
                onClick={onClose}
                className="flex-1 btn-corporate-muted"
                disabled={editarMutation.isLoading}
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={editarMutation.isLoading}
                className="flex-1 btn-success-solid disabled:opacity-50 inline-flex items-center justify-center gap-2"
              >
                {editarMutation.isLoading ? (
                  'Guardando...'
                ) : (
                  <>
                    <Save className="w-5 h-5" />
                    Guardar
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

// Componente de Comisiones SOAT
function ComisionesSOAT({
  sucursalId,
  puedeEscribir,
}: {
  sucursalId?: string;
  puedeEscribir: boolean;
}) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [comisionEditar, setComisionEditar] = useState<any>(null);
  
  const { data: comisiones, isLoading } = useQuery({
    queryKey: ['comisiones-soat', sucursalId || 'catalogo'],
    queryFn: () => tarifasApi.obtenerComisionesSOAT(sucursalId),
  });

  const eliminarMutation = useMutation({
    mutationFn: tarifasApi.eliminarComisionSOAT,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['comisiones-soat'] });
      showToast('success', 'Comisión eliminada', 'La comisión SOAT se eliminó correctamente.');
    },
    onError: (error: any) => {
      showToast(
        'error',
        'Error al eliminar comisión',
        apiErrorText(error, 'No fue posible eliminar la comisión SOAT.')
      );
    },
  });

  const handleEliminar = (comision: any) => {
    if (window.confirm(`¿Confirmas eliminar la comisión de ${comision.tipo_vehiculo}?\n\nValor: ${formatCOP(comision.valor_comision)}`)) {
      eliminarMutation.mutate(comision.id);
    }
  };

  if (isLoading) {
    return <LoadingSpinner message="Cargando comisiones SOAT..." />;
  }

  return (
    <div>
       <div className="mb-6 flex items-center justify-between">
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-2 flex items-center gap-2">
              <Shield className="w-7 h-7" />
              Comisiones SOAT
            </h2>
            <p className="text-slate-600">
              Configura cuánto recibes por cada SOAT vendido según el tipo de vehículo
            </p>
          </div>
          {puedeEscribir ? (
          <button
            onClick={() => setComisionEditar({ id: null })}
            className="btn-corporate-primary px-4 inline-flex items-center gap-2"
          >
            <Plus className="w-5 h-5" />
            Nueva Comisión
          </button>
          ) : null}
        </div>

      {!comisiones || comisiones.length === 0 ? (
        <div className="section-card p-6 text-center py-12">
          <div className="flex justify-center mb-4">
            <AlertTriangle className="w-16 h-16 text-yellow-500" />
          </div>
          <h3 className="text-xl font-bold text-slate-900 mb-2">No hay comisiones configuradas</h3>
          <p className="text-slate-600 mb-4">
            Configura una comisión para iniciar el registro de ventas SOAT.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {comisiones.map((comision) => {
            // Corregir el formato de fecha para que muestre el año correcto
            const fechaInicioLabel = formatDateShort(comision.vigencia_inicio);
            const fechaFinLabel = comision.vigencia_fin ? formatDateShort(comision.vigencia_fin) : null;
            const IconoVehiculo = comision.tipo_vehiculo === 'moto' ? Bike : Car;
            
            return (
              <div key={comision.id} className="section-card p-6">
                <div className="flex items-start gap-4">
                  <div className="flex-shrink-0">
                    <IconoVehiculo className="w-16 h-16 text-slate-600" />
                  </div>
                  <div className="flex-1">
                    <h4 className="text-2xl font-bold text-slate-900 capitalize mb-2">
                      {comision.tipo_vehiculo}
                    </h4>
                    <p className="text-sm text-slate-600 mb-3">
                      Vigencia: {fechaInicioLabel}
                      {fechaFinLabel && ` - ${fechaFinLabel}`}
                    </p>
                    
                    <div className="mb-4">
                      <p className="text-xs text-slate-600 mb-1">Comisión por SOAT vendido</p>
                      <p className="text-3xl font-bold text-secondary-700">
                        {formatCOP(comision.valor_comision)}
                      </p>
                    </div>

                    <div className="flex gap-2">
                      <button
                        onClick={() => setComisionEditar(comision)}
                        className="flex-1 btn-corporate-primary px-4 inline-flex items-center justify-center gap-2"
                      >
                        <Edit className="w-4 h-4" />
                        Editar
                      </button>
                      <button
                        onClick={() => handleEliminar(comision)}
                        disabled={eliminarMutation.isLoading}
                        className="btn-corporate-danger px-4 disabled:opacity-50 inline-flex items-center justify-center"
                        title="Eliminar"
                      >
                        <Trash2 className="w-5 h-5" />
                      </button>
                      <span
                        className={`px-4 py-2 rounded-lg text-sm font-bold inline-flex items-center gap-2 ${
                          comision.activa 
                            ? 'bg-green-100 text-green-800' 
                            : 'bg-gray-100 text-gray-600'
                        }`}
                      >
                        {comision.activa ? (
                          <>
                            <CheckCircle2 className="w-4 h-4" />
                            Activa
                          </>
                        ) : (
                          <>
                            <XCircle className="w-4 h-4" />
                            Inactiva
                          </>
                        )}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Modal editar comisión */}
      {comisionEditar && (
        <ModalEditarComisionSOAT 
          comision={comisionEditar} 
          onClose={() => setComisionEditar(null)}
          sucursalId={sucursalId}
        />
      )}
    </div>
  );
}

// Modal para crear/editar comisión SOAT
function ModalEditarComisionSOAT({
  comision,
  onClose,
  sucursalId,
}: {
  comision: any;
  onClose: () => void;
  sucursalId?: string;
}) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const esNuevo = !comision.id;
  
  const [formData, setFormData] = useState({
    tipo_vehiculo: comision.tipo_vehiculo || 'moto',
    valor_comision: comision.valor_comision || 0,
    vigencia_inicio: comision.vigencia_inicio || new Date().toISOString().split('T')[0],
    vigencia_fin: comision.vigencia_fin || '',
    activa: comision.activa ?? true,
  });

  const mutation = useMutation({
    mutationFn: (data: any) => {
      if (esNuevo) {
        return tarifasApi.crearComisionSOAT(data);
      }
      return tarifasApi.actualizarComisionSOAT(comision.id, data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['comisiones-soat'] });
      showToast(
        'success',
        esNuevo ? 'Comisión creada' : 'Comisión actualizada',
        esNuevo
          ? 'La comisión SOAT fue creada correctamente.'
          : 'La comisión SOAT fue actualizada correctamente.'
      );
      onClose();
    },
    onError: (error: any) => {
      showToast(
        'error',
        esNuevo ? 'Error al crear comisión' : 'Error al actualizar comisión',
        apiErrorText(
          error,
          `No fue posible ${esNuevo ? 'crear' : 'actualizar'} la comisión. Intenta nuevamente.`
        )
      );
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    mutation.mutate({ ...formData, sucursal_id: sucursalId || null });
  };

  const IconoVehiculo = formData.tipo_vehiculo === 'moto' ? Bike : Car;

  return (
    <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="modal-panel max-w-2xl w-full">
        <div className="p-6">
          {/* Header */}
          <div className="modal-header-sticky -mx-6 px-6 pt-1 pb-4 flex justify-between items-start mb-6 border-b border-slate-200">
            <div className="flex items-center gap-3">
              <IconoVehiculo className="w-10 h-10 text-slate-600" />
              <div>
                <h3 className="text-2xl font-bold text-slate-900 capitalize">
                  {esNuevo ? 'Nueva' : 'Editar'} Comisión SOAT
                </h3>
                <p className="text-sm text-slate-600 mt-1">
                  {esNuevo ? 'Configura una nueva comisión' : 'Ajusta el valor de la comisión'}
                </p>
              </div>
            </div>
            <button onClick={onClose} className="modal-close-btn inline-flex items-center justify-center text-2xl">
              <span aria-hidden>×</span>
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            {/* Tipo de Vehículo - solo en crear */}
            {esNuevo && (
              <div>
                <label className="block text-sm font-bold text-gray-900 mb-2">
                  Tipo de Vehículo
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <button
                    type="button"
                    onClick={() => setFormData({ ...formData, tipo_vehiculo: 'moto' })}
                    className={`p-4 rounded-lg border-2 transition-all ${
                      formData.tipo_vehiculo === 'moto'
                        ? 'border-brand-600 bg-brand-50'
                        : 'border-slate-300 hover:border-slate-400'
                    }`}
                  >
                    <Bike className="w-8 h-8 mx-auto mb-2" />
                    <p className="font-semibold">Moto</p>
                  </button>
                  <button
                    type="button"
                    onClick={() => setFormData({ ...formData, tipo_vehiculo: 'carro' })}
                    className={`p-4 rounded-lg border-2 transition-all ${
                      formData.tipo_vehiculo === 'carro'
                        ? 'border-brand-600 bg-brand-50'
                        : 'border-slate-300 hover:border-slate-400'
                    }`}
                  >
                    <Car className="w-8 h-8 mx-auto mb-2" />
                    <p className="font-semibold">Carro</p>
                  </button>
                </div>
              </div>
            )}

            {/* Valor de la Comisión */}
            <div>
              <label className="block text-sm font-bold text-gray-900 mb-2 flex items-center gap-2">
                <DollarSign className="w-4 h-4" />
                Valor de la Comisión
              </label>
              <div className="relative">
                <span className="absolute left-4 top-1/2 -translate-y-1/2 text-2xl font-bold text-slate-400">$</span>
                <input
                  type="number"
                  value={formData.valor_comision}
                  onWheel={preventNumberWheelChange}
                  onChange={(e) => {
                    const valor = parseInt(e.target.value);
                    setFormData({ ...formData, valor_comision: isNaN(valor) ? 0 : valor });
                  }}
                  className="input-corporate text-2xl text-center font-bold pl-12"
                  required
                  step="any"
                  min={0}
                />
              </div>
              <p className="text-xs text-slate-500 mt-2 text-center">
                Comisión que recibe el CDA por cada SOAT vendido
              </p>
            </div>

            {/* Vigencia - solo en crear */}
            {esNuevo && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-bold text-gray-900 mb-2">
                    Vigencia Inicio
                  </label>
                  <input
                    type="date"
                    value={formData.vigencia_inicio}
                    onChange={(e) => setFormData({ ...formData, vigencia_inicio: e.target.value })}
                    className="input-corporate"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-bold text-gray-900 mb-2">
                    Vigencia Fin (opcional)
                  </label>
                  <input
                    type="date"
                    value={formData.vigencia_fin}
                    onChange={(e) => setFormData({ ...formData, vigencia_fin: e.target.value })}
                    className="input-corporate"
                  />
                </div>
              </div>
            )}

            {/* Estado Activo/Inactivo */}
            <div>
              <label className="flex items-center gap-3 cursor-pointer p-4 border-2 border-slate-300 rounded-lg hover:bg-slate-50 transition-colors">
                <input
                  type="checkbox"
                  checked={formData.activa}
                  onChange={(e) => setFormData({ ...formData, activa: e.target.checked })}
                  className="w-5 h-5"
                />
                <div>
                  <span className="font-semibold text-slate-900 block flex items-center gap-2">
                    {formData.activa ? (
                      <>
                        <CheckCircle2 className="w-4 h-4" />
                        Comisión Activa
                      </>
                    ) : (
                      <>
                        <XCircle className="w-4 h-4" />
                        Comisión Inactiva
                      </>
                    )}
                  </span>
                  <span className="text-sm text-slate-600">
                    {formData.activa ? 'Se aplicará en las ventas de SOAT' : 'No se aplicará automáticamente'}
                  </span>
                </div>
              </label>
            </div>

            {/* Botones */}
            <div className="modal-footer-sticky -mx-6 px-6 flex gap-3">
              <button
                type="button"
                onClick={onClose}
                className="flex-1 btn-corporate-muted"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={mutation.isLoading}
                className="flex-1 btn-primary-solid disabled:opacity-50"
              >
                {mutation.isLoading ? 'Guardando...' : esNuevo ? 'Crear Comisión' : 'Guardar Cambios'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

