import { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import type { MovimientoTesoreria } from '../api/tesoreria';
import { useAuth } from '../contexts/AuthContext';
import Layout from '../components/Layout';
import LoadingSpinner from '../components/LoadingSpinner';
import ContadorEfectivo, { type DesgloseEfectivo } from '../components/ContadorEfectivo';
import NotificacionesCierreCaja from '../components/NotificacionesCierreCaja';
import { tesoreriaApi } from '../api/tesoreria';
import { reportesApi } from '../api/reportes';
import { factusApi } from '../api/factus';
import { proveedoresCatalogoApi } from '../api/proveedoresCatalogo';
import ProveedorCatalogoPicker from '../components/ProveedorCatalogoPicker';
import { RetencionEstimadaMotorInline } from '../components/RetencionEstimadaMotorCallout';
import { formatCurrency } from '../utils/formatNumber';
import { formatDateShort, formatDateTimeShort, formatTime, colombiaTodayYmd } from '../utils/formatDate';
import { extractApiErrorMessage } from '../utils/apiError';
import {
  Vault,
  BarChart3,
  Plus,
  FileText,
  AlertTriangle,
  Wallet,
  TrendingUp,
  TrendingDown,
  ArrowUpCircle,
  ArrowDownCircle,
  Building2,
  Banknote,
  CreditCard,
  Smartphone,
  Clock,
  Search,
  Download,
  Trash2,
  FileUp,
  X,
  Eye,
  ArrowRight,
} from 'lucide-react';

/** Valores alineados con el backend (`BENEFICIARIO_TIPOS_IDENTIFICACION_TESORERIA`). */
const TIPOS_IDENTIFICACION_BENEFICIARIO_TESORERIA = [
  'NIT',
  'C.C',
  'TARJETA DE IDENTIDAD',
  'C.E',
  'PASAPORTE',
  'P.E.P',
] as const;

export default function TesoreriaPage() {
  const [vistaActual, setVistaActual] = useState<'dashboard' | 'recaudo' | 'registrar' | 'historial'>('dashboard');

  return (
    <Layout title="Tesorería - Caja Fuerte">
      <section className="module-hero">
        <p className="module-hero-title flex items-center gap-3">
          <Vault className="w-7 h-7 text-slate-600" />
          Tesorería - Caja Fuerte
        </p>
        <p className="module-hero-subtitle">
          Centralización del dinero del CDA: efectivo, recaudo de ventas y lo que entra por fuera de Caja
        </p>
      </section>

      {/* Navegación de vistas */}
      <section className="module-tabs mb-6">
        <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setVistaActual('dashboard')}
          className={`module-tab inline-flex items-center gap-2 ${
            vistaActual === 'dashboard' ? 'module-tab-active' : ''
          }`}
        >
          <BarChart3 className="w-5 h-5" />
          Dashboard
        </button>
        <button
          type="button"
          onClick={() => setVistaActual('recaudo')}
          className={`module-tab inline-flex items-center gap-2 ${
            vistaActual === 'recaudo' ? 'module-tab-active' : ''
          }`}
        >
          <Wallet className="w-5 h-5" />
          Recaudo
        </button>
        <button
          type="button"
          onClick={() => setVistaActual('registrar')}
          className={`module-tab inline-flex items-center gap-2 ${
            vistaActual === 'registrar' ? 'module-tab-active' : ''
          }`}
        >
          <Plus className="w-5 h-5" />
          Registrar Movimiento
        </button>
        <button
          type="button"
          onClick={() => setVistaActual('historial')}
          className={`module-tab inline-flex items-center gap-2 ${
            vistaActual === 'historial' ? 'module-tab-active' : ''
          }`}
        >
          <FileText className="w-5 h-5" />
          Historial
        </button>
        </div>
      </section>

      {/* Contenido según vista */}
      {vistaActual === 'dashboard' && <Dashboard onVerRecaudo={() => setVistaActual('recaudo')} />}
      {vistaActual === 'recaudo' && <Recaudo />}
      {vistaActual === 'registrar' && <RegistrarMovimiento />}
      {vistaActual === 'historial' && <Historial />}
    </Layout>
  );
}

// ==================== DASHBOARD ====================
function Dashboard({ onVerRecaudo }: { onVerRecaudo: () => void }) {
  const { user } = useAuth();
  const [consolidarTodas, setConsolidarTodas] = useState(false);
  const showConsolidar = user?.rol === 'gerente' || user?.rol === 'contador';
  const scopeParams = showConsolidar && consolidarTodas ? { consolidar_todas: true } : {};

  const { data: saldo, isLoading: loadingSaldo } = useQuery({
    queryKey: ['tesoreria-saldo', consolidarTodas],
    queryFn: () => tesoreriaApi.obtenerSaldoActual(scopeParams),
    refetchInterval: 30000,
    staleTime: 10000,
  });

  const { data: resumen, isLoading: loadingResumen } = useQuery({
    queryKey: ['tesoreria-resumen', consolidarTodas],
    queryFn: () => tesoreriaApi.obtenerResumen(scopeParams),
    refetchInterval: 60000,
    staleTime: 30000,
  });

  const { data: desglose } = useQuery({
    queryKey: ['tesoreria-desglose', consolidarTodas],
    queryFn: () => tesoreriaApi.obtenerDesgloseSaldo(scopeParams),
    enabled: !!saldo,
    refetchInterval: 60000,
    staleTime: 30000,
  });

  const { data: desgloseEfectivo } = useQuery({
    queryKey: ['tesoreria-desglose-efectivo', consolidarTodas],
    queryFn: () => tesoreriaApi.obtenerDesgloseEfectivo(scopeParams),
    enabled: !!saldo,
    refetchInterval: 60000,
    staleTime: 30000,
  });

  const { data: movimientos, isLoading: loadingMovimientos } = useQuery({
    queryKey: ['tesoreria-movimientos-recientes', consolidarTodas],
    queryFn: () =>
      tesoreriaApi.listarMovimientos({ limit: 5, solo_activos: true, ...scopeParams }),
    enabled: !!saldo,
    refetchInterval: 60000,
    staleTime: 30000,
  });

  const { data: recaudoResumen } = useQuery({
    queryKey: ['tesoreria-recaudo-resumen', 'dashboard', consolidarTodas],
    queryFn: () => tesoreriaApi.obtenerResumenRecaudo(scopeParams),
    refetchInterval: 30000,
    staleTime: 10000,
  });

  // Mostrar loading solo para queries principales
  if (loadingSaldo || loadingResumen) {
    return <LoadingSpinner message="Cargando panel de tesorería..." />;
  }

  const saldoActual = saldo?.saldo_actual || 0;
  const alertaSaldoBajo = resumen?.saldo_bajo_umbral || false;
  const efectivoCajaFuerte = Number(
    desglose?.desglose?.efectivo ?? desgloseEfectivo?.total_efectivo ?? 0,
  );
  const recaudoSaldo =
    Number(recaudoResumen?.saldos?.cuenta_principal ?? 0) +
    Number(recaudoResumen?.saldos?.nequi ?? 0) +
    Number(recaudoResumen?.saldos?.daviplata ?? 0);
  const ingresosNoVenta =
    Number(desglose?.desglose?.transferencia ?? 0) +
    Number(desglose?.desglose?.consignacion ?? 0) +
    Number(desglose?.desglose?.cheque ?? 0);
  const dineroCda = efectivoCajaFuerte + recaudoSaldo + ingresosNoVenta;
  const recaudoHoy = Number(recaudoResumen?.total ?? 0);
  const nombreCuenta =
    (recaudoResumen?.cuenta_principal_nombre || '').trim() || 'Cuenta principal';

  return (
    <div className="space-y-6">
      {/* Notificaciones de cierre de caja */}
      <NotificacionesCierreCaja />

      {showConsolidar && (
        <label className="flex items-center gap-2 text-sm text-slate-700 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={consolidarTodas}
            onChange={(e) => setConsolidarTodas(e.target.checked)}
            className="rounded border-slate-300"
          />
          Ver tesorería consolidada (todas las sedes)
        </label>
      )}

      {/* Alerta de saldo bajo */}
      {alertaSaldoBajo && (
        <div className="bg-red-50 border-2 border-red-400 rounded-xl p-4">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-8 h-8 text-red-600" />
            <div>
              <h3 className="text-lg font-bold text-red-900">
                Saldo por debajo del umbral mínimo
              </h3>
              <p className="text-sm text-red-700">
                Saldo actual: ${formatCurrency(saldoActual)} | 
                Umbral mínimo: ${formatCurrency(resumen?.umbral_minimo || 0)}
              </p>
            </div>
          </div>
        </div>
      )}

      <div className="section-card p-5 sm:p-6">
        <h3 className="text-xl font-bold mb-1 flex items-center gap-2 text-slate-900">
          <Vault className="w-6 h-6 text-slate-600" />
          Dinero del CDA
        </h3>
        <p className="text-sm text-slate-500 mb-3">
          Efectivo en caja fuerte + recaudo electrónico + cheque y movimientos antiguos que no son venta
        </p>
        <p className="text-3xl sm:text-5xl font-bold text-slate-900 break-words">
          ${formatCurrency(dineroCda)}
        </p>
        <p className="text-xs text-slate-500 mt-2">
          Actualizado: {saldo?.fecha_calculo ? formatDateTimeShort(saldo.fecha_calculo) : ''}
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="section-card p-5 sm:p-6">
          <h3 className="text-lg font-bold mb-1 flex items-center gap-2 text-slate-900">
            <Banknote className="w-5 h-5 text-green-600" />
            Efectivo en caja fuerte
          </h3>
          <p className="text-3xl font-bold mb-2 text-slate-900 break-words">
            ${formatCurrency(efectivoCajaFuerte)}
          </p>
          <p className="text-sm text-slate-600">
            Lo físico en la bóveda. Lo alimenta el cierre de caja de la cajera (traslado a tesorería).
          </p>
        </div>

        <div className="section-card p-5 sm:p-6">
          <h3 className="text-lg font-bold mb-1 flex items-center gap-2 text-slate-900">
            <Smartphone className="w-5 h-5 text-slate-600" />
            Recaudo electrónico
          </h3>
          <p className="text-3xl font-bold mb-2 text-slate-900 break-words">
            ${formatCurrency(recaudoSaldo)}
          </p>
          <p className="text-sm text-slate-600 mb-3">
            Saldo en bancos y billeteras: ventas de Caja (también la parte electrónica de un mixto) y los movimientos de tesorería que salen o entran por esas fuentes.
          </p>
          <div className="grid grid-cols-3 gap-2 text-xs text-slate-600 mb-3">
            <div className="rounded-lg bg-slate-50 p-2">
              <p className="font-semibold text-slate-800 truncate">{nombreCuenta}</p>
              <p className="text-sm font-bold text-slate-900">
                ${formatCurrency(recaudoResumen?.saldos?.cuenta_principal || 0)}
              </p>
            </div>
            <div className="rounded-lg bg-slate-50 p-2">
              <p className="font-semibold text-slate-800">Nequi</p>
              <p className="text-sm font-bold text-slate-900">
                ${formatCurrency(recaudoResumen?.saldos?.nequi || 0)}
              </p>
            </div>
            <div className="rounded-lg bg-slate-50 p-2">
              <p className="font-semibold text-slate-800">Daviplata</p>
              <p className="text-sm font-bold text-slate-900">
                ${formatCurrency(recaudoResumen?.saldos?.daviplata || 0)}
              </p>
            </div>
          </div>
          <p className="text-xs text-slate-500 mb-3">
            Hoy se cobró ${formatCurrency(recaudoHoy)} en ventas. El saldo de arriba ya descuenta pagos de tesorería (como el de Nequi).
          </p>
          <button
            type="button"
            onClick={onVerRecaudo}
            className="btn-pos btn-secondary text-sm inline-flex items-center gap-1"
          >
            Ver detalle en Recaudo
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>

        <div className="section-card p-5 sm:p-6">
          <h3 className="text-lg font-bold mb-1 flex items-center gap-2 text-slate-900">
            <Building2 className="w-5 h-5 text-brand-600" />
            Ingresos que no son venta
          </h3>
          <p className="text-3xl font-bold mb-2 text-slate-900 break-words">
            ${formatCurrency(ingresosNoVenta)}
          </p>
          <p className="text-sm text-slate-600 mb-3">
            Cheque y movimientos antiguos. Un préstamo o consignación nueva a Nequi, Daviplata o la cuenta del CDA se registra en Tesorería y mueve el saldo de Recaudo.
          </p>
          <div className="space-y-1 text-sm text-slate-700">
            <div className="flex justify-between">
              <span>Transferencia</span>
              <span className="font-semibold">${formatCurrency(desglose?.desglose?.transferencia || 0)}</span>
            </div>
            <div className="flex justify-between">
              <span>Consignación</span>
              <span className="font-semibold">${formatCurrency(desglose?.desglose?.consignacion || 0)}</span>
            </div>
            <div className="flex justify-between">
              <span>Cheque</span>
              <span className="font-semibold">${formatCurrency(desglose?.desglose?.cheque || 0)}</span>
            </div>
          </div>
          <p className="text-xs text-slate-500 mt-3">
            Se registra en Tesorería → Registrar movimiento (no es un cobro de Caja).
          </p>
        </div>
      </div>

      {/* Grid de resumen */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Ingresos del mes */}
        <div className="section-card p-5">
          <p className="text-sm text-emerald-700 mb-1 flex items-center gap-1">
            <TrendingUp className="w-4 h-4" />
            Ingresos del mes (caja fuerte)
          </p>
          <p className="text-2xl sm:text-3xl font-bold text-emerald-900 break-words">
            ${formatCurrency(resumen?.total_ingresos ?? 0)}
          </p>
        </div>

        {/* Egresos del mes */}
        <div className="section-card p-5">
          <p className="text-sm text-red-700 mb-1 flex items-center gap-1">
            <TrendingDown className="w-4 h-4" />
            Egresos del mes (caja fuerte)
          </p>
          <p className="text-2xl sm:text-3xl font-bold text-red-900 break-words">
            ${formatCurrency(resumen?.total_egresos ?? 0)}
          </p>
        </div>

        {/* Movimientos */}
        <div className="section-card p-5">
          <p className="text-sm text-slate-600 mb-1 flex items-center gap-1">
            <FileText className="w-4 h-4" />
            Movimientos de caja fuerte
          </p>
          <p className="text-3xl font-bold text-slate-900">
            {resumen?.cantidad_movimientos || 0}
          </p>
        </div>
      </div>

      <div className="section-card p-5 sm:p-6">
          <h3 className="text-xl font-bold text-slate-900 mb-4 flex items-center gap-2">
            <Banknote className="w-6 h-6 text-green-600" />
            Efectivo en caja fuerte
          </h3>
          <div className="mb-4 p-4 bg-secondary-100 border-2 border-secondary-400 rounded-lg">
            <p className="text-sm text-secondary-700 mb-1">Total en Efectivo (libros)</p>
            <p className="text-3xl font-bold text-secondary-900">
              ${formatCurrency(desglose?.desglose.efectivo ?? desgloseEfectivo?.total_efectivo ?? 0)}
            </p>
            <p className="text-xs text-secondary-600 mt-2">
              Coincide con el saldo por método «efectivo» en tesorería. El detalle por billetes y monedas solo
              incluye movimientos que registraron desglose.
            </p>
          </div>

          {desgloseEfectivo &&
            typeof desgloseEfectivo.total_desglosado === 'number' &&
            Math.abs((desgloseEfectivo.total_efectivo || 0) - desgloseEfectivo.total_desglosado) > 0.5 && (
              <div className="mb-3 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
                Parte del efectivo no tiene desglose por denominación (datos antiguos o migrados).{' '}
                <span className="font-semibold">
                  Suma del desglose mostrado: ${formatCurrency(desgloseEfectivo.total_desglosado)}
                </span>
                {' · '}
                <span className="font-semibold">
                  Total contable: ${formatCurrency(desgloseEfectivo.total_efectivo || 0)}
                </span>
              </div>
            )}

          {desgloseEfectivo && (
            <div className="space-y-2">
              <p className="text-sm font-bold text-slate-700 mb-2 flex items-center gap-1">
                <Banknote className="w-4 h-4" />
                Desglose por Denominación:
              </p>
              
              {/* Billetes */}
              <div className="space-y-1">
                {desgloseEfectivo.desglose.billetes_100000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$100.000 x {desgloseEfectivo.desglose.billetes_100000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_100000 * 100000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.billetes_50000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$50.000 x {desgloseEfectivo.desglose.billetes_50000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_50000 * 50000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.billetes_20000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$20.000 x {desgloseEfectivo.desglose.billetes_20000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_20000 * 20000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.billetes_10000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$10.000 x {desgloseEfectivo.desglose.billetes_10000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_10000 * 10000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.billetes_5000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$5.000 x {desgloseEfectivo.desglose.billetes_5000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_5000 * 5000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.billetes_2000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$2.000 x {desgloseEfectivo.desglose.billetes_2000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_2000 * 2000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.billetes_1000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$1.000 x {desgloseEfectivo.desglose.billetes_1000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.billetes_1000 * 1000)}</span>
                  </div>
                )}

                {/* Monedas */}
                {desgloseEfectivo.desglose.monedas_1000 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$1.000 x {desgloseEfectivo.desglose.monedas_1000}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.monedas_1000 * 1000)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.monedas_500 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$500 x {desgloseEfectivo.desglose.monedas_500}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.monedas_500 * 500)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.monedas_200 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$200 x {desgloseEfectivo.desglose.monedas_200}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.monedas_200 * 200)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.monedas_100 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$100 x {desgloseEfectivo.desglose.monedas_100}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.monedas_100 * 100)}</span>
                  </div>
                )}
                {desgloseEfectivo.desglose.monedas_50 > 0 && (
                  <div className="flex justify-between text-sm">
                    <span>$50 x {desgloseEfectivo.desglose.monedas_50}</span>
                    <span className="font-semibold">${formatCurrency(desgloseEfectivo.desglose.monedas_50 * 50)}</span>
                  </div>
                )}
              </div>
            </div>
          )}
      </div>

      {/* Últimos movimientos */}
      <div className="section-card p-5 sm:p-6">
        <h3 className="text-xl font-bold text-slate-900 mb-4 flex items-center gap-2">
          <Clock className="w-6 h-6 text-primary-600" />
          Movimientos Recientes
        </h3>
        {loadingMovimientos ? (
          <div className="text-center py-8">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto"></div>
            <p className="text-sm text-slate-500 mt-2">Cargando movimientos recientes...</p>
          </div>
        ) : movimientos && movimientos.length > 0 ? (
          <div className="space-y-3">
            {movimientos.map((mov) => (
              <div key={mov.id} className="flex justify-between items-center p-3 bg-slate-50 rounded-lg">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className={`px-2 py-1 rounded text-xs font-semibold flex items-center gap-1 ${
                      mov.tipo === 'ingreso' 
                        ? 'bg-emerald-100 text-emerald-800' 
                        : 'bg-red-100 text-red-800'
                    }`}>
                      {mov.tipo === 'ingreso' ? (
                        <><ArrowDownCircle className="w-3 h-3" /> Ingreso</>
                      ) : (
                        <><ArrowUpCircle className="w-3 h-3" /> Egreso</>
                      )}
                    </span>
                    <span className="text-xs text-slate-500">
                      {formatDateShort(mov.fecha_movimiento)}
                    </span>
                  </div>
                  <div className="text-sm font-medium text-slate-900">
                    {mov.beneficiario ? (
                      <>
                        <span className="font-semibold block">{mov.beneficiario}</span>
                        {mov.beneficiario_tipo_identificacion ? (
                          <span className="text-xs text-slate-500 font-normal block">
                            {mov.beneficiario_tipo_identificacion}
                            {mov.beneficiario_numero_identificacion
                              ? ` · ${mov.beneficiario_numero_identificacion}`
                              : ''}
                          </span>
                        ) : mov.beneficiario_numero_identificacion ? (
                          <span className="text-xs text-slate-500 font-normal block">
                            {mov.beneficiario_numero_identificacion}
                          </span>
                        ) : null}
                        <span className="text-slate-700 font-normal block mt-0.5">{mov.concepto}</span>
                      </>
                    ) : (
                      mov.concepto
                    )}
                  </div>
                </div>
                <p className={`text-xl font-bold ml-4 ${
                  mov.tipo === 'ingreso' ? 'text-green-600' : 'text-red-600'
                }`}>
                  {mov.tipo === 'ingreso' ? '+' : '-'}${formatCurrency(Math.abs(mov.monto))}
                </p>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-center text-slate-500 py-8">No hay movimientos recientes</p>
        )}
      </div>
    </div>
  );
}

function etiquetaDestinoRecaudo(destino: string, nombreCuenta = 'Cuenta principal'): string {
  if (destino === 'cuenta_principal') return nombreCuenta;
  if (destino === 'nequi') return 'Nequi';
  if (destino === 'daviplata') return 'Daviplata';
  return destino;
}

function etiquetaOrigenRecaudo(origen: string): string {
  if (origen === 'datafono_debito') return 'Datáfono débito';
  if (origen === 'datafono_credito') return 'Datáfono crédito';
  if (origen === 'transferencia') return 'Transferencia';
  if (origen === 'barrido') return 'Barrido';
  if (origen === 'comision_datafono') return 'Comisión datáfono';
  if (origen === 'tesoreria') return 'Tesorería';
  return origen;
}

// ==================== RECAUDO ====================
function Recaudo() {
  const { user, refreshTenantUser } = useAuth();
  const queryClient = useQueryClient();
  const [consolidarTodas, setConsolidarTodas] = useState(false);
  const hoyLocal = colombiaTodayYmd();
  const [fechaDesde, setFechaDesde] = useState(hoyLocal);
  const [fechaHasta, setFechaHasta] = useState(hoyLocal);
  const [barridoOrigen, setBarridoOrigen] = useState<'nequi' | 'daviplata' | null>(null);
  const [barridoMonto, setBarridoMonto] = useState('');
  const [barridoComprobante, setBarridoComprobante] = useState('');
  const [netoExtracto, setNetoExtracto] = useState('');
  const [mensaje, setMensaje] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [nombreEdit, setNombreEdit] = useState('');
  const [editandoNombre, setEditandoNombre] = useState(false);
  const showConsolidar = user?.rol === 'gerente' || user?.rol === 'contador';
  const puedeEscribir = !consolidarTodas;
  const rangoUnSoloDia = fechaDesde === fechaHasta;
  const scopeParams = {
    fecha_desde: fechaDesde,
    fecha_hasta: fechaHasta,
    ...(showConsolidar && consolidarTodas ? { consolidar_todas: true } : {}),
  };

  const invalidarRecaudo = () => {
    queryClient.invalidateQueries({ queryKey: ['tesoreria-recaudo-resumen'] });
    queryClient.invalidateQueries({ queryKey: ['tesoreria-recaudo-movimientos'] });
  };

  const { data: resumen, isLoading: loadingResumen } = useQuery({
    queryKey: ['tesoreria-recaudo-resumen', fechaDesde, fechaHasta, consolidarTodas],
    queryFn: () => tesoreriaApi.obtenerResumenRecaudo(scopeParams),
    refetchInterval: 30000,
    staleTime: 10000,
  });

  const { data: movimientos = [], isLoading: loadingMovs } = useQuery({
    queryKey: ['tesoreria-recaudo-movimientos', fechaDesde, fechaHasta, consolidarTodas],
    queryFn: () => tesoreriaApi.listarMovimientosRecaudo(scopeParams),
    refetchInterval: 30000,
    staleTime: 10000,
  });

  const saldoPrincipal = Number(resumen?.saldos?.cuenta_principal ?? 0);
  const saldoNequi = Number(resumen?.saldos?.nequi ?? 0);
  const saldoDaviplata = Number(resumen?.saldos?.daviplata ?? 0);
  const datafonoHoy = Number(resumen?.cuenta_principal_desglose?.datafono ?? 0);
  const xferHoy = Number(resumen?.cuenta_principal_desglose?.transferencia ?? 0);
  const concil = resumen?.conciliacion_datafono;
  const nombreCuenta = (resumen?.cuenta_principal_nombre || '').trim() || 'Cuenta principal';

  useEffect(() => {
    if (editandoNombre) return;
    const actual = (resumen?.cuenta_principal_nombre || '').trim();
    setNombreEdit(actual && actual.toLowerCase() !== 'cuenta principal' ? actual : '');
  }, [resumen?.cuenta_principal_nombre, editandoNombre]);
  const brutoDatafono = Number(concil?.bruto ?? 0);
  const comisionDatafono = Number(concil?.comision ?? 0);
  const netoCalculado = Number(netoExtracto || 0);
  const comisionPreview = brutoDatafono - netoCalculado;

  const barridoMutation = useMutation({
    mutationFn: () =>
      tesoreriaApi.barrerRecaudo({
        origen_destino: barridoOrigen as 'nequi' | 'daviplata',
        monto: Number(barridoMonto),
        numero_comprobante: barridoComprobante.trim() || undefined,
      }),
    onSuccess: () => {
      setMensaje({
        type: 'success',
        text: `Barrido registrado. La plata ya está en ${nombreCuenta} en el libro.`,
      });
      setBarridoOrigen(null);
      setBarridoMonto('');
      setBarridoComprobante('');
      invalidarRecaudo();
    },
    onError: (error) => {
      setMensaje({
        type: 'error',
        text: extractApiErrorMessage(error, 'No fue posible registrar el barrido.'),
      });
    },
  });

  const conciliarMutation = useMutation({
    mutationFn: () =>
      tesoreriaApi.conciliarDatafono({
        fecha: fechaHasta,
        neto_extracto: Number(netoExtracto),
      }),
    onSuccess: () => {
      setMensaje({
        type: 'success',
        text: 'Conciliación registrada. El datáfono ya estaba en la cuenta principal; esto solo descuenta la comisión.',
      });
      setNetoExtracto('');
      invalidarRecaudo();
    },
    onError: (error) => {
      setMensaje({
        type: 'error',
        text: extractApiErrorMessage(error, 'No fue posible conciliar el datáfono.'),
      });
    },
  });

  const nombreMutation = useMutation({
    mutationFn: (nombre: string) => tesoreriaApi.actualizarCuentaPrincipal(nombre),
    onSuccess: async (data) => {
      setEditandoNombre(false);
      setMensaje({
        type: 'success',
        text: `Caja mostrará esta cuenta en transferencias: ${data.cuenta_principal_nombre}.`,
      });
      invalidarRecaudo();
      try {
        await refreshTenantUser();
      } catch {
        /* Caja recarga el nombre en el próximo /auth/me */
      }
    },
    onError: (error) => {
      setMensaje({
        type: 'error',
        text: extractApiErrorMessage(error, 'No fue posible guardar el nombre de la cuenta.'),
      });
    },
  });

  const anularMutation = useMutation({
    mutationFn: (id: string) => tesoreriaApi.anularMovimientoRecaudo(id),
    onSuccess: () => {
      setMensaje({ type: 'success', text: 'Movimiento de recaudo anulado.' });
      invalidarRecaudo();
    },
    onError: (error) => {
      setMensaje({
        type: 'error',
        text: extractApiErrorMessage(error, 'No fue posible anular el movimiento.'),
      });
    },
  });

  const abrirBarrido = (origen: 'nequi' | 'daviplata') => {
    const saldo = origen === 'nequi' ? saldoNequi : saldoDaviplata;
    setBarridoOrigen(origen);
    setBarridoMonto(String(Math.max(0, Math.round(saldo))));
    setMensaje(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-4">
        <div>
          <label className="block text-sm font-semibold text-slate-700 mb-1">Desde</label>
          <input
            type="date"
            value={fechaDesde}
            max={fechaHasta}
            onChange={(e) => {
              const v = e.target.value;
              setFechaDesde(v);
              if (fechaHasta && v > fechaHasta) setFechaHasta(v);
            }}
            className="input-pos"
          />
        </div>
        <div>
          <label className="block text-sm font-semibold text-slate-700 mb-1">Hasta</label>
          <input
            type="date"
            value={fechaHasta}
            min={fechaDesde}
            onChange={(e) => {
              const v = e.target.value;
              setFechaHasta(v);
              if (fechaDesde && v < fechaDesde) setFechaDesde(v);
            }}
            className="input-pos"
          />
        </div>
        {showConsolidar && (
          <label className="inline-flex items-center gap-2 text-sm text-slate-700 pb-2">
            <input
              type="checkbox"
              checked={consolidarTodas}
              onChange={(e) => setConsolidarTodas(e.target.checked)}
              className="rounded border-slate-300"
            />
            Ver recaudo consolidado (todas las sedes)
          </label>
        )}
      </div>

      {mensaje && (
        <div
          className={`rounded-lg border px-3 py-2 text-sm ${
            mensaje.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
              : 'border-red-200 bg-red-50 text-red-900'
          }`}
        >
          {mensaje.text}
        </div>
      )}

      <div className="section-card p-5 sm:p-6">
        <h3 className="text-xl font-bold mb-1 flex items-center gap-2 text-slate-900">
          <Wallet className="w-6 h-6 text-slate-600" />
          Recaudo cobrado en el período
        </h3>
        <p className="text-sm text-slate-500 mb-4">
          Ventas electrónicas de Caja del {fechaDesde === fechaHasta ? fechaDesde : `${fechaDesde} al ${fechaHasta}`},
          incluido el tramo electrónico de un pago mixto (débito/crédito a la cuenta; transferencia al destino que eligió el cajero).
          Un pago de tesorería no baja este total: baja el saldo de esa fuente.
        </p>
        {loadingResumen ? (
          <LoadingSpinner />
        ) : (
          <p className="text-3xl sm:text-5xl font-bold text-slate-900">
            ${formatCurrency(resumen?.total || 0)}
          </p>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="section-card p-5">
          <p className="text-sm text-slate-600 mb-1 flex items-center gap-1">
            <Building2 className="w-4 h-4" />
            {nombreCuenta}
          </p>
          <p className="text-2xl font-bold text-slate-900">${formatCurrency(saldoPrincipal)}</p>
          {puedeEscribir && (
            <div className="mt-2">
              {editandoNombre ? (
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="text"
                    value={nombreEdit}
                    onChange={(e) => setNombreEdit(e.target.value)}
                    className="input-pos text-sm"
                    maxLength={80}
                    placeholder="Ej. Davivienda, Bancolombia"
                  />
                  <button
                    type="button"
                    className="btn-pos btn-primary text-xs"
                    disabled={nombreMutation.isLoading}
                    onClick={() => nombreMutation.mutate(nombreEdit.trim())}
                  >
                    Guardar
                  </button>
                  <button
                    type="button"
                    className="btn-pos btn-secondary text-xs"
                    onClick={() => setEditandoNombre(false)}
                  >
                    Cancelar
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="text-xs text-slate-600 underline"
                  onClick={() => setEditandoNombre(true)}
                >
                  Cambiar banco o nombre de la cuenta
                </button>
              )}
            </div>
          )}
          <p className="text-xs text-slate-500 mt-2">
            En el período: datáfono ${formatCurrency(datafonoHoy)} · transferencias ${formatCurrency(xferHoy)}
          </p>
          {brutoDatafono > 0 && (
            <p className="text-xs text-slate-600 mt-1">
              Datáfono {concil?.conciliado ? 'neto' : 'bruto'}: $
              {formatCurrency(concil?.neto ?? brutoDatafono)}
              {concil?.conciliado
                ? ` (comisión $${formatCurrency(comisionDatafono)})`
                : ' — pendiente conciliar'}
            </p>
          )}
        </div>
        <div className="section-card p-5">
          <p className="text-sm text-slate-600 mb-1 flex items-center gap-1">
            <Smartphone className="w-4 h-4" />
            Nequi
          </p>
          <p className="text-2xl font-bold text-slate-900">${formatCurrency(saldoNequi)}</p>
          <p className="text-xs text-slate-500 mt-2">
            Cobrado en el período ${formatCurrency(resumen?.por_destino?.nequi || 0)}
          </p>
          {puedeEscribir && saldoNequi > 0 && (
            <button
              type="button"
              className="mt-3 btn-pos btn-secondary text-sm inline-flex items-center gap-1"
              onClick={() => abrirBarrido('nequi')}
            >
              Barrer a {nombreCuenta}
              <ArrowRight className="w-4 h-4" />
            </button>
          )}
        </div>
        <div className="section-card p-5">
          <p className="text-sm text-slate-600 mb-1 flex items-center gap-1">
            <Smartphone className="w-4 h-4" />
            Daviplata
          </p>
          <p className="text-2xl font-bold text-slate-900">${formatCurrency(saldoDaviplata)}</p>
          <p className="text-xs text-slate-500 mt-2">
            Cobrado en el período ${formatCurrency(resumen?.por_destino?.daviplata || 0)}
          </p>
          {puedeEscribir && saldoDaviplata > 0 && (
            <button
              type="button"
              className="mt-3 btn-pos btn-secondary text-sm inline-flex items-center gap-1"
              onClick={() => abrirBarrido('daviplata')}
            >
              Barrer a {nombreCuenta}
              <ArrowRight className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {barridoOrigen && puedeEscribir && (
        <div className="section-card p-5 border-2 border-purple-200">
          <h3 className="text-lg font-bold text-slate-900 mb-2">
            Barrer {barridoOrigen === 'nequi' ? 'Nequi' : 'Daviplata'} a {nombreCuenta}
          </h3>
          <p className="text-sm text-slate-600 mb-4">
            Esto no es un traslado de caja fuerte: alguien saca de la billetera y consigna a la cuenta bancaria del CDA.
          </p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">Monto</label>
              <input
                type="number"
                min="1"
                value={barridoMonto}
                onChange={(e) => setBarridoMonto(e.target.value)}
                className="input-pos"
              />
            </div>
            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">Comprobante (opcional)</label>
              <input
                type="text"
                value={barridoComprobante}
                onChange={(e) => setBarridoComprobante(e.target.value)}
                className="input-pos"
                maxLength={50}
              />
            </div>
            <div className="flex items-end gap-2">
              <button
                type="button"
                className="btn-pos btn-primary"
                disabled={barridoMutation.isLoading || Number(barridoMonto) <= 0}
                onClick={() => barridoMutation.mutate()}
              >
                {barridoMutation.isLoading ? 'Registrando...' : 'Confirmar barrido'}
              </button>
              <button
                type="button"
                className="btn-pos btn-secondary"
                onClick={() => setBarridoOrigen(null)}
              >
                Cancelar
              </button>
            </div>
          </div>
        </div>
      )}

      {puedeEscribir && rangoUnSoloDia && brutoDatafono > 0 && (
        <div className="section-card p-5">
          <h3 className="text-lg font-bold text-slate-900 mb-1 flex items-center gap-2">
            <CreditCard className="w-5 h-5" />
            Conciliar datáfono del día
          </h3>
          <p className="text-sm text-slate-600 mb-4">
            El débito y el crédito ya van a {nombreCuenta}. Aquí solo se descuenta la comisión del extracto.
            Bruto Caja: ${formatCurrency(brutoDatafono)}.
          </p>
          {concil?.conciliado ? (
            <p className="text-sm text-emerald-800">
              Ya conciliado. Neto ${formatCurrency(concil.neto)} · comisión ${formatCurrency(comisionDatafono)}.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
              <div>
                <label className="block text-sm font-semibold text-slate-700 mb-1">
                  Neto del extracto
                </label>
                <input
                  type="number"
                  min="0"
                  value={netoExtracto}
                  onChange={(e) => setNetoExtracto(e.target.value)}
                  className="input-pos"
                  placeholder={String(Math.round(brutoDatafono))}
                />
              </div>
              <p className="text-sm text-slate-600 pb-2">
                Comisión a registrar:{' '}
                <strong>
                  ${formatCurrency(Number.isFinite(comisionPreview) ? Math.max(0, comisionPreview) : 0)}
                </strong>
              </p>
              <button
                type="button"
                className="btn-pos btn-primary"
                disabled={
                  conciliarMutation.isLoading ||
                  netoExtracto === '' ||
                  Number(netoExtracto) < 0 ||
                  Number(netoExtracto) >= brutoDatafono
                }
                onClick={() => conciliarMutation.mutate()}
              >
                {conciliarMutation.isLoading ? 'Registrando...' : 'Registrar comisión'}
              </button>
            </div>
          )}
        </div>
      )}

      <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
        En un mixto, el efectivo va al arqueo; débito y crédito a la cuenta principal; la transferencia al destino marcado (Nequi, Daviplata o la cuenta). CrediSmart y Sistecrédito son cartera: no entran a recaudo ni a caja fuerte.
      </p>

      <div className="section-card p-5">
        <h3 className="text-lg font-bold text-slate-900 mb-4 flex items-center gap-2">
          <CreditCard className="w-5 h-5" />
          Movimientos
        </h3>
        {loadingMovs ? (
          <LoadingSpinner />
        ) : movimientos.length === 0 ? (
          <p className="text-center text-slate-500 py-8">
            No hay recaudo electrónico en este período. Arranca con los cobros nuevos (no hay backfill).
          </p>
        ) : (
          <div className="table-shell">
            <table className="table-enterprise w-full">
              <thead>
                <tr>
                  <th>Fecha</th>
                  <th>Placa</th>
                  <th>Destino</th>
                  <th>Origen</th>
                  <th>Concepto</th>
                  <th className="table-enterprise-col-monto">Monto</th>
                  <th className="table-enterprise-col-actions">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {movimientos.map((mov) => {
                  const esEgreso = (mov.tipo || 'ingreso') === 'egreso';
                  const seAnulaDesdeRecaudo =
                    !mov.caja_id &&
                    (mov.origen === 'barrido' ||
                      mov.origen === 'comision_datafono' ||
                      mov.origen === 'tesoreria');
                  return (
                    <tr key={mov.id}>
                      <td>
                        {formatDateTimeShort(mov.fecha_movimiento)}
                      </td>
                      <td className="font-semibold">{mov.placa || '—'}</td>
                      <td>{etiquetaDestinoRecaudo(mov.destino, nombreCuenta)}</td>
                      <td>{etiquetaOrigenRecaudo(mov.origen)}</td>
                      <td className="text-sm text-slate-700">{mov.concepto}</td>
                      <td
                        className={`table-enterprise-col-monto font-bold ${
                          esEgreso ? 'text-red-700' : 'text-slate-900'
                        }`}
                      >
                        {esEgreso ? '−' : ''}${formatCurrency(Number(mov.monto) || 0)}
                      </td>
                      <td className="table-enterprise-col-actions">
                        {puedeEscribir && seAnulaDesdeRecaudo && (
                          <button
                            type="button"
                            className="text-sm text-red-700 hover:underline"
                            disabled={anularMutation.isLoading}
                            onClick={() => anularMutation.mutate(mov.id)}
                          >
                            Anular
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

// ==================== REGISTRAR MOVIMIENTO ====================
function RegistrarMovimiento() {
  const queryClient = useQueryClient();
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [tipoMovimiento, setTipoMovimiento] = useState<'ingreso' | 'egreso'>('egreso');
  const { data: factusCfg } = useQuery({
    queryKey: ['factus-settings'],
    queryFn: () => factusApi.getSettings(),
    staleTime: 60_000,
  });
  const { data: proveedoresCatalogo = [] } = useQuery({
    queryKey: ['proveedores-catalogo'],
    queryFn: () => proveedoresCatalogoApi.listar(true),
    staleTime: 30_000,
  });
  const [formData, setFormData] = useState({
    categoria: '',
    monto: '',
    concepto: '',
    proveedor_catalogo_id: '',
    beneficiario: '',
    beneficiario_tipo_identificacion: '',
    beneficiario_numero_identificacion: '',
    beneficiario_direccion: '',
    beneficiario_email: '',
    beneficiario_telefono: '',
    beneficiario_factus_municipality_id: '',
    metodo_pago: 'efectivo',
    numero_comprobante: '',
  });

  const usarCatalogoProveedor = formData.proveedor_catalogo_id.trim().length > 0;
  const montoNumericoTesoreria = parseFloat(formData.monto) || 0;
  const proveedorDatosCompletos =
    tipoMovimiento !== 'egreso' ||
    usarCatalogoProveedor ||
    (formData.beneficiario.trim().length >= 2 &&
      Boolean(formData.beneficiario_tipo_identificacion.trim()) &&
      formData.beneficiario_numero_identificacion.trim().length >= 4 &&
      formData.beneficiario_direccion.trim().length >= 8 &&
      formData.beneficiario_email.trim().includes('@') &&
      formData.beneficiario_telefono.replace(/\D/g, '').length >= 7 &&
      formData.beneficiario_factus_municipality_id.trim().length > 0);
  const [desgloseEfectivo, setDesgloseEfectivo] = useState<DesgloseEfectivo | null>(null);

  const [modalConfirmar, setModalConfirmar] = useState<{
    payload: Record<string, unknown>;
    resumen: { label: string; value: string }[];
    monto: number;
  } | null>(null);

  // Obtener categorías
  const { data: categorias, isLoading: loadingCategorias, isError: errorCategorias } = useQuery({
    queryKey: ['tesoreria-categorias'],
    queryFn: tesoreriaApi.obtenerCategorias,
  });

  // Obtener inventario de denominaciones disponibles (solo para egresos en efectivo)
  const { data: inventarioDisponible } = useQuery({
    queryKey: ['tesoreria-inventario-disponible'],
    queryFn: () => tesoreriaApi.obtenerDesgloseEfectivo(),
    enabled: tipoMovimiento === 'egreso' && formData.metodo_pago === 'efectivo',
    refetchInterval: 30000,
  });

  const fuenteRecaudo =
    formData.metodo_pago === 'nequi' ||
    formData.metodo_pago === 'daviplata' ||
    formData.metodo_pago === 'cuenta_principal';
  const { data: recaudoResumenForm } = useQuery({
    queryKey: ['tesoreria-recaudo-resumen', 'registrar'],
    queryFn: () => tesoreriaApi.obtenerResumenRecaudo(),
    enabled: fuenteRecaudo,
    staleTime: 10000,
  });
  const saldoFuenteRecaudo =
    formData.metodo_pago === 'nequi'
      ? Number(recaudoResumenForm?.saldos?.nequi ?? 0)
      : formData.metodo_pago === 'daviplata'
        ? Number(recaudoResumenForm?.saldos?.daviplata ?? 0)
        : formData.metodo_pago === 'cuenta_principal'
          ? Number(recaudoResumenForm?.saldos?.cuenta_principal ?? 0)
          : 0;

  // Hook de mutación (debe estar antes de cualquier return)
  const registrarMutation = useMutation({
    mutationFn: tesoreriaApi.crearMovimiento,
    onSuccess: async (movimientoCreado) => {
      // Invalidar TODAS las queries de tesorería (incluso las inactivas)
      queryClient.invalidateQueries({ queryKey: ['tesoreria-saldo'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-resumen'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-movimientos-recientes'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-desglose'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-movimientos'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-recaudo-resumen'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-recaudo-movimientos'] });
      
      // Refetch inmediato de las queries importantes
      queryClient.refetchQueries({ queryKey: ['tesoreria-saldo'] });
      queryClient.refetchQueries({ queryKey: ['tesoreria-resumen'] });
      queryClient.refetchQueries({ queryKey: ['tesoreria-movimientos-recientes'] });
      queryClient.refetchQueries({ queryKey: ['tesoreria-desglose'] });
      queryClient.refetchQueries({ queryKey: ['tesoreria-desglose-efectivo'] });
      queryClient.refetchQueries({ queryKey: ['tesoreria-inventario-disponible'] });
      queryClient.refetchQueries({ queryKey: ['tesoreria-recaudo-resumen'] });
      
      // Si es egreso, descargar comprobante automáticamente
      if (tipoMovimiento === 'egreso' && movimientoCreado?.id) {
        try {
          await tesoreriaApi.descargarComprobanteEgreso(movimientoCreado.id);
        } catch {
          setFeedback({
            type: 'error',
            message: 'El movimiento fue registrado, pero no fue posible descargar el comprobante.',
          });
        }
      }
      
      // Limpiar formulario
      setFormData({
        categoria: '',
        monto: '',
        concepto: '',
        proveedor_catalogo_id: '',
        beneficiario: '',
        beneficiario_tipo_identificacion: '',
        beneficiario_numero_identificacion: '',
        beneficiario_direccion: '',
        beneficiario_email: '',
        beneficiario_telefono: '',
        beneficiario_factus_municipality_id: '',
        metodo_pago: 'efectivo',
        numero_comprobante: '',
      });
      setDesgloseEfectivo(null); // Limpiar desglose también
      
      const mensaje = tipoMovimiento === 'egreso' 
        ? 'Egreso registrado exitosamente. El comprobante se está descargando.'
        : 'Ingreso registrado exitosamente.';
      setFeedback({ type: 'success', message: mensaje });
    },
    onError: (error: any) => {
      console.error('Error al registrar movimiento:', error);
      setFeedback({
        type: 'error',
        message: error.response?.data?.detail || 'No fue posible registrar el movimiento. Intenta nuevamente.',
      });
    },
  });

  useEffect(() => {
    if (!modalConfirmar) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !registrarMutation.isLoading) {
        setModalConfirmar(null);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modalConfirmar, registrarMutation.isLoading]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);

    const monto = parseFloat(formData.monto);
    
    // Validar desglose de efectivo si el método de pago es efectivo
    if (formData.metodo_pago === 'efectivo') {
      // El desglose es obligatorio
      if (!desgloseEfectivo) {
        setFeedback({
          type: 'error',
          message: 'El desglose de efectivo es obligatorio. Especifica las denominaciones de billetes y monedas.',
        });
        return;
      }
      
      const calcularTotal = (d: DesgloseEfectivo): number => {
        return (
          d.billetes_100000 * 100000 +
          d.billetes_50000 * 50000 +
          d.billetes_20000 * 20000 +
          d.billetes_10000 * 10000 +
          d.billetes_5000 * 5000 +
          d.billetes_2000 * 2000 +
          d.billetes_1000 * 1000 +
          d.monedas_1000 * 1000 +
          d.monedas_500 * 500 +
          d.monedas_200 * 200 +
          d.monedas_100 * 100 +
          d.monedas_50 * 50
        );
      };
      const totalDesglose = calcularTotal(desgloseEfectivo);
      
      // Validar que el total no sea cero
      if (totalDesglose === 0) {
        setFeedback({
          type: 'error',
          message: 'Debes especificar las denominaciones de billetes y monedas. El desglose no puede estar vacío.',
        });
        return;
      }
      
      // Validar que coincida con el monto
      if (totalDesglose !== monto) {
        setFeedback({
          type: 'error',
          message: `El desglose de efectivo ($${formatCurrency(totalDesglose)}) no coincide con el monto ($${formatCurrency(monto)}). Ajusta las denominaciones para que coincidan.`,
        });
        return;
      }
    }

    if (tipoMovimiento === 'egreso' && !formData.proveedor_catalogo_id.trim()) {
      const ben = formData.beneficiario.trim();
      const tid = formData.beneficiario_tipo_identificacion.trim();
      const numId = formData.beneficiario_numero_identificacion.trim();
      if (ben.length < 2) {
        setFeedback({
          type: 'error',
          message: 'Indica el beneficiario / pagado a (mínimo 2 caracteres).',
        });
        return;
      }
      if (!tid) {
        setFeedback({
          type: 'error',
          message: 'Selecciona el tipo de identificación del beneficiario.',
        });
        return;
      }
      if (numId.length < 4) {
        setFeedback({
          type: 'error',
          message: 'Indica el número de identificación del beneficiario (mínimo 4 caracteres).',
        });
        return;
      }
      const dir = formData.beneficiario_direccion.trim();
      if (dir.length < 8) {
        setFeedback({
          type: 'error',
          message: 'Indique la dirección del proveedor (mínimo 8 caracteres), requerida para documento soporte DIAN.',
        });
        return;
      }
      const em = formData.beneficiario_email.trim().toLowerCase();
      const at = em.indexOf('@');
      if (at < 1) {
        setFeedback({ type: 'error', message: 'Indique un correo electrónico válido del proveedor.' });
        return;
      }
      const dom = em.slice(at + 1);
      if (!dom.includes('.') || dom.length < 3) {
        setFeedback({ type: 'error', message: 'Indique un correo electrónico válido del proveedor.' });
        return;
      }
      const tel = formData.beneficiario_telefono.replace(/\D/g, '');
      if (tel.length < 7) {
        setFeedback({
          type: 'error',
          message: 'Indique celular o teléfono del proveedor (mínimo 7 dígitos).',
        });
        return;
      }
      const midStr = formData.beneficiario_factus_municipality_id.trim();
      const mid = midStr ? parseInt(midStr, 10) : NaN;
      if (!midStr || Number.isNaN(mid) || mid < 1) {
        setFeedback({
          type: 'error',
          message: 'Seleccione o indique el id de municipio del proveedor en Factus.',
        });
        return;
      }
    }

    const data: Record<string, unknown> = {
      tipo: tipoMovimiento,
      [tipoMovimiento === 'ingreso' ? 'categoria_ingreso' : 'categoria_egreso']: formData.categoria,
      monto,
      concepto: formData.concepto.trim(),
      metodo_pago: formData.metodo_pago,
      numero_comprobante: formData.numero_comprobante || undefined,
    };

    if (tipoMovimiento === 'egreso') {
      const pid = formData.proveedor_catalogo_id.trim();
      if (pid) {
        data.proveedor_catalogo_id = pid;
      } else {
        data.beneficiario = formData.beneficiario.trim();
        data.beneficiario_tipo_identificacion = formData.beneficiario_tipo_identificacion.trim();
        data.beneficiario_numero_identificacion = formData.beneficiario_numero_identificacion.trim();
        data.beneficiario_direccion = formData.beneficiario_direccion.trim();
        data.beneficiario_email = formData.beneficiario_email.trim().toLowerCase();
        data.beneficiario_telefono = formData.beneficiario_telefono.trim();
        data.beneficiario_factus_municipality_id = parseInt(
          formData.beneficiario_factus_municipality_id.trim(),
          10,
        );
      }
    }
    
    // Incluir desglose si es efectivo
    if (formData.metodo_pago === 'efectivo' && desgloseEfectivo) {
      data.desglose_efectivo = desgloseEfectivo;
    }

    const categoriasLista =
      tipoMovimiento === 'ingreso'
        ? categorias?.ingresos ?? []
        : categorias?.egresos ?? [];
    const catLabel =
      categoriasLista.find((c) => c.value === formData.categoria)?.label ??
      formData.categoria;
    const metodoLabel =
      categorias?.metodos_pago?.find((m) => m.value === formData.metodo_pago)?.label ??
      formData.metodo_pago;

    const resumen: { label: string; value: string }[] = [
      {
        label: 'Operación',
        value:
          tipoMovimiento === 'ingreso'
            ? 'Ingreso: el dinero entra a la caja fuerte (tesorería).'
            : 'Egreso: el dinero sale de la caja fuerte (tesorería).',
      },
      { label: 'Categoría', value: catLabel || '—' },
      {
        label: 'Monto',
        value: `$${formatCurrency(monto)}`,
      },
    ];
    if (tipoMovimiento === 'egreso') {
      if (formData.proveedor_catalogo_id.trim()) {
        resumen.push({
          label: 'Proveedor',
          value: `Catálogo · ${formData.beneficiario.trim() || '—'}`,
        });
      } else {
        resumen.push({ label: 'Beneficiario / Pagado a', value: formData.beneficiario.trim() });
      }
      resumen.push({
        label: 'Tipo de identificación',
        value: formData.beneficiario_tipo_identificacion.trim(),
      });
      resumen.push({
        label: 'No. identificación',
        value: formData.beneficiario_numero_identificacion.trim(),
      });
      resumen.push({ label: 'Dirección proveedor', value: formData.beneficiario_direccion.trim() });
      resumen.push({ label: 'Correo proveedor', value: formData.beneficiario_email.trim().toLowerCase() });
      resumen.push({ label: 'Teléfono proveedor', value: formData.beneficiario_telefono.trim() });
      resumen.push({
        label: 'Municipio Factus (id)',
        value: formData.beneficiario_factus_municipality_id.trim(),
      });
    }
    resumen.push({ label: 'Concepto / Detalle', value: formData.concepto.trim() });
    resumen.push({ label: 'Método de pago', value: metodoLabel });
    if (formData.numero_comprobante.trim()) {
      resumen.push({ label: 'Número de comprobante', value: formData.numero_comprobante.trim() });
    }
    if (formData.metodo_pago === 'efectivo') {
      resumen.push({
        label: 'Efectivo',
        value: 'Se registrará el desglose por billetes y monedas indicado abajo en el formulario.',
      });
    }

    setModalConfirmar({ payload: data, resumen, monto });
  };

  const categoriasDisponibles = tipoMovimiento === 'ingreso' 
    ? categorias?.ingresos || []
    : categorias?.egresos || [];

  // Mostrar loading si aún no hay categorías
  if (loadingCategorias) {
    return (
      <div className="max-w-3xl mx-auto">
        <div className="section-card p-6">
          <LoadingSpinner message="Cargando formulario..." />
        </div>
      </div>
    );
  }

  // Mostrar error si no se pudieron cargar las categorías
  if (errorCategorias || !categorias) {
    return (
      <div className="max-w-3xl mx-auto">
        <div className="section-card p-6">
          <div className="bg-red-50 border-2 border-red-200 rounded-lg p-6 text-center">
            <div className="flex items-center justify-center gap-2 mb-2">
              <AlertTriangle className="w-6 h-6 text-red-600" />
              <p className="text-red-800 font-bold text-lg">
                No fue posible cargar el formulario
              </p>
            </div>
            <p className="text-red-600 text-sm">
              No fue posible cargar las categorías. Verifica la conexión con el backend.
            </p>
            <button 
              onClick={() => window.location.reload()} 
              className="mt-4 btn-pos btn-primary"
            >
              Recargar Página
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto">
      <div className="section-card p-5 sm:p-6">
        <h3 className="text-2xl font-bold text-slate-900 mb-6 flex items-center gap-2">
          <Plus className="w-7 h-7 text-primary-600" />
          Registrar Movimiento
        </h3>

        {feedback && (
          <div
            className={`mb-6 rounded-lg border p-3 text-sm ${
              feedback.type === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : 'bg-red-50 border-red-200 text-red-800'
            }`}
          >
            {feedback.message}
          </div>
        )}

        {registrarMutation.isError && (
          <div className="bg-red-50 border-2 border-red-200 rounded-lg p-4 mb-6 flex items-center justify-center gap-2">
            <AlertTriangle className="w-5 h-5 text-red-600" />
            <p className="text-red-800 font-semibold">
              No fue posible registrar el movimiento
            </p>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          {/* Tipo de movimiento */}
          <div className="mb-6">
            <label className="block text-lg font-bold text-slate-900 mb-3">
              Tipo de Movimiento
            </label>
            <div className="grid grid-cols-2 gap-4">
              <button
                type="button"
                onClick={() => setTipoMovimiento('ingreso')}
                className={`p-4 rounded-lg border-2 font-semibold transition-all ${
                  tipoMovimiento === 'ingreso'
                    ? 'border-brand-600 bg-brand-50 text-brand-900 scale-105'
                    : 'border-gray-300 bg-white text-gray-700 hover:border-brand-400'
                }`}
              >
                <ArrowDownCircle className="w-10 h-10 mx-auto mb-2" />
                <div className="font-bold">INGRESO</div>
                <div className="text-xs opacity-75">Dinero que entra</div>
              </button>
              <button
                type="button"
                onClick={() => setTipoMovimiento('egreso')}
                className={`p-4 rounded-lg border-2 font-semibold transition-all ${
                  tipoMovimiento === 'egreso'
                    ? 'border-red-600 bg-red-50 text-red-900 scale-105'
                    : 'border-gray-300 bg-white text-gray-700 hover:border-red-400'
                }`}
              >
                <ArrowUpCircle className="w-10 h-10 mx-auto mb-2" />
                <div className="font-bold">EGRESO</div>
                <div className="text-xs opacity-75">Dinero que sale</div>
              </button>
            </div>
          </div>

          {/* Categoría */}
          <div className="mb-6">
            <label className="block text-lg font-bold text-slate-900 mb-3">
              Categoría
            </label>
            <select
              value={formData.categoria}
              onChange={(e) => setFormData({ ...formData, categoria: e.target.value })}
              required
              className="input-pos"
            >
              <option value="">Selecciona una categoría</option>
              {categoriasDisponibles.map((cat) => (
                <option key={cat.value} value={cat.value}>
                  {cat.label}
                </option>
              ))}
            </select>
          </div>

          {/* Monto */}
          <div className="mb-6">
            <label className="block text-lg font-bold text-slate-900 mb-3">
              Monto
            </label>
            <div className="relative">
              <span className="absolute left-4 top-1/2 -translate-y-1/2 text-2xl font-bold text-gray-400">$</span>
              <input
                type="text"
                inputMode="numeric"
                value={formData.monto}
                onChange={(e) => {
                  const value = e.target.value.replace(/[^0-9]/g, '');
                  setFormData({ ...formData, monto: value });
                }}
                onBlur={(e) => {
                  const num = parseInt(e.target.value) || 0;
                  if (num > 0) {
                    setFormData({ ...formData, monto: num.toString() });
                  }
                }}
                className="input-pos text-2xl text-left font-bold pl-12 pr-4"
                placeholder="Ejemplo: 2000000"
                required
                style={{ width: '100%' }}
              />
            </div>
            {formData.monto && parseFloat(formData.monto) > 0 && (
              <p className="mt-2 text-lg text-center text-slate-700 font-semibold">
                Valor: <span className="text-primary-600">${formatCurrency(parseFloat(formData.monto))}</span>
              </p>
            )}
          </div>

          {/* Beneficiario (solo para egresos) */}
          {tipoMovimiento === 'egreso' && (
            <>
              <div className="mb-6 rounded-xl border border-indigo-200 bg-indigo-50/60 p-4">
                <label className="block text-sm font-bold text-slate-900 mb-1">
                  Proveedor del catálogo (recomendado)
                </label>
                <ProveedorCatalogoPicker
                  proveedores={proveedoresCatalogo}
                  selectedId={formData.proveedor_catalogo_id}
                  onSelect={(p) =>
                    setFormData((f) => ({
                      ...f,
                      proveedor_catalogo_id: p.id,
                      beneficiario: p.razon_social_rut,
                      beneficiario_tipo_identificacion: p.tipo_identificacion,
                      beneficiario_numero_identificacion: p.numero_identificacion,
                      beneficiario_direccion: p.direccion,
                      beneficiario_email: p.email,
                      beneficiario_telefono: p.telefono,
                      beneficiario_factus_municipality_id: String(p.factus_municipality_id),
                    }))
                  }
                  onClear={() => setFormData((f) => ({ ...f, proveedor_catalogo_id: '' }))}
                  inputClassName="input-pos"
                />
                <p className="text-xs text-slate-600 mt-2">
                  Busque por nombre, alias o documento. Sin proveedor del catálogo, use la captura manual del RUT.
                </p>
              </div>
              {usarCatalogoProveedor && montoNumericoTesoreria > 0 && (
                <RetencionEstimadaMotorInline
                  enabled
                  montoPositivo={montoNumericoTesoreria}
                  conceptoRetencionDse={
                    proveedoresCatalogo.find((p) => p.id === formData.proveedor_catalogo_id)
                      ?.concepto_retencion_dse
                  }
                />
              )}
              <div className="mb-6">
                <label className="block text-lg font-bold text-slate-900 mb-3">
                  Beneficiario / Pagado a
                </label>
                <input
                  type="text"
                  value={formData.beneficiario}
                  onChange={(e) => setFormData({ ...formData, beneficiario: e.target.value })}
                  className="input-pos"
                  placeholder="Nombre de la persona o entidad"
                  minLength={2}
                  required={!usarCatalogoProveedor}
                  readOnly={usarCatalogoProveedor}
                />
              </div>
              <div className="mb-6">
                <label className="block text-lg font-bold text-slate-900 mb-3">
                  Tipo de identificación
                </label>
                <select
                  value={formData.beneficiario_tipo_identificacion}
                  onChange={(e) =>
                    setFormData({ ...formData, beneficiario_tipo_identificacion: e.target.value })
                  }
                  className="input-pos"
                  required={!usarCatalogoProveedor}
                  disabled={usarCatalogoProveedor}
                >
                  <option value="">Selecciona un tipo</option>
                  {TIPOS_IDENTIFICACION_BENEFICIARIO_TESORERIA.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
              <div className="mb-6">
                <label className="block text-lg font-bold text-slate-900 mb-3">
                  Número de identificación
                </label>
                <input
                  type="text"
                  inputMode="text"
                  autoComplete="off"
                  value={formData.beneficiario_numero_identificacion}
                  onChange={(e) =>
                    setFormData({ ...formData, beneficiario_numero_identificacion: e.target.value })
                  }
                  className="input-pos"
                  placeholder="Ej: 1234567890, 900.123.456-7"
                  minLength={4}
                  maxLength={80}
                  required={!usarCatalogoProveedor}
                  readOnly={usarCatalogoProveedor}
                />
                <p className="text-xs text-slate-500 mt-1">
                  C.C./T.I.: si hay dos DV posibles, deberá usar guion como en el RUT. NIT empresa sin ambigüedad puede ir
                  solo dígitos. El PDF puede decir «NIT». No uses este campo en el concepto.
                </p>
              </div>
              <div className="mb-6 rounded-xl border border-slate-200 bg-slate-50/80 p-4 space-y-4">
                <p className="text-sm font-bold text-slate-900">
                  Datos del proveedor para documento soporte (DIAN / Factus)
                </p>
                <p className="text-xs text-slate-600">
                  Nombre y documento deben coincidir con el <strong>RUT</strong> del proveedor ante la DIAN.
                </p>
                <div>
                  <label className="block text-sm font-bold text-slate-900 mb-1">Dirección completa</label>
                  <textarea
                    value={formData.beneficiario_direccion}
                    onChange={(e) => setFormData({ ...formData, beneficiario_direccion: e.target.value })}
                    className="input-pos min-h-[72px]"
                    placeholder="Calle, número, barrio, ciudad…"
                    minLength={8}
                    required={!usarCatalogoProveedor}
                    readOnly={usarCatalogoProveedor}
                  />
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-bold text-slate-900 mb-1">Correo electrónico</label>
                    <input
                      type="email"
                      autoComplete="off"
                      value={formData.beneficiario_email}
                      onChange={(e) => setFormData({ ...formData, beneficiario_email: e.target.value })}
                      className="input-pos"
                      placeholder="proveedor@ejemplo.com"
                      required={!usarCatalogoProveedor}
                      readOnly={usarCatalogoProveedor}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-bold text-slate-900 mb-1">Celular o teléfono</label>
                    <input
                      type="tel"
                      inputMode="tel"
                      value={formData.beneficiario_telefono}
                      onChange={(e) => setFormData({ ...formData, beneficiario_telefono: e.target.value })}
                      className="input-pos"
                      placeholder="Mínimo 7 dígitos"
                      required={!usarCatalogoProveedor}
                      readOnly={usarCatalogoProveedor}
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-bold text-slate-900 mb-1">
                    Id municipio Factus del proveedor
                  </label>
                  <input
                    type="text"
                    inputMode="numeric"
                    autoComplete="off"
                    className="input-pos"
                    placeholder="Ej: 1097"
                    value={formData.beneficiario_factus_municipality_id}
                    onChange={(e) => {
                      const idDigits = e.target.value.replace(/\D/g, '').slice(0, 8);
                      setFormData((f) => ({ ...f, beneficiario_factus_municipality_id: idDigits }));
                    }}
                    disabled={factusCfg?.modo !== 'factus' || usarCatalogoProveedor}
                  />
                  <p className="text-xs text-slate-500 mt-1">
                    Con proveedor del catálogo el id viene del registro guardado. Sin catálogo, use el mismo id numérico de
                    Factus que en Organización (no el código DIAN); en modo manual puede pegar el id que indique
                    administración.
                  </p>
                </div>
              </div>
            </>
          )}

          {/* Concepto */}
          <div className="mb-6">
            <label className="block text-lg font-bold text-slate-900 mb-3">
              Concepto / Detalle
            </label>
            <textarea
              value={formData.concepto}
              onChange={(e) => setFormData({ ...formData, concepto: e.target.value })}
              className="input-pos"
              rows={3}
              placeholder="Describe el motivo o detalle del pago (sin repetir el número de documento)…"
              minLength={5}
              required
            />
          </div>

          {/* Fuente / medio */}
          <div className="mb-6">
            <label className="block text-lg font-bold text-slate-900 mb-3">
              Fuente / medio de pago
            </label>
            <select
              value={formData.metodo_pago}
              onChange={(e) => setFormData({ ...formData, metodo_pago: e.target.value })}
              className="input-pos"
              required
            >
              {!categorias?.metodos_pago || categorias.metodos_pago.length === 0 ? (
                <option value="">Cargando fuentes...</option>
              ) : (
                categorias.metodos_pago.map((metodo) => (
                  <option key={metodo.value} value={metodo.value}>
                    {metodo.label}
                  </option>
                ))
              )}
            </select>
            <p className="text-xs text-slate-500 mt-2">
              Efectivo mueve la caja fuerte. Nequi, Daviplata y la cuenta del CDA mueven el saldo de Recaudo de esa fuente.
            </p>
            {fuenteRecaudo && (
              <p className="text-sm text-slate-700 mt-2">
                Saldo actual en esta fuente: ${formatCurrency(saldoFuenteRecaudo)}
                {tipoMovimiento === 'egreso' && montoNumericoTesoreria > saldoFuenteRecaudo ? (
                  <span className="text-red-700"> — no alcanza para este egreso.</span>
                ) : null}
              </p>
            )}
          </div>

          {/* Número de comprobante */}
          <div className="mb-6">
            <label className="block text-lg font-bold text-slate-900 mb-3">
              Número de Comprobante (Opcional)
            </label>
            <input
              type="text"
              value={formData.numero_comprobante}
              onChange={(e) => setFormData({ ...formData, numero_comprobante: e.target.value })}
              className="input-pos"
              placeholder="Ej: Factura 12345, Cheque 678"
            />
          </div>

          {/* Contador de Efectivo - Solo si el método de pago es efectivo */}
          {formData.metodo_pago === 'efectivo' && formData.monto && parseFloat(formData.monto) > 0 && (
            <div className="mb-6">
              {tipoMovimiento === 'egreso' && inventarioDisponible && (
                <div className="mb-4 bg-brand-50 border border-brand-200 rounded-lg p-4">
                  <p className="text-sm font-bold text-brand-900 mb-2 flex items-center gap-2">
                    <Banknote className="w-5 h-5" />
                    Denominaciones Disponibles en Caja
                  </p>
                  <p className="text-xs text-brand-700">
                    Total efectivo: <span className="font-bold">${formatCurrency(inventarioDisponible.total_efectivo || 0)}</span>
                  </p>
                </div>
              )}
              
              <ContadorEfectivo 
                montoDeclarado={parseFloat(formData.monto)}
                onChange={setDesgloseEfectivo}
                esEgreso={tipoMovimiento === 'egreso'}
                desgloseDisponible={
                  tipoMovimiento === 'egreso' && inventarioDisponible?.desglose
                    ? (inventarioDisponible.desglose as unknown as DesgloseEfectivo)
                    : undefined
                }
              />
            </div>
          )}

          {/* Botones */}
          <div className="flex gap-4">
            <button
              type="button"
              onClick={() => setFormData({
                categoria: '',
                monto: '',
                concepto: '',
                proveedor_catalogo_id: '',
                beneficiario: '',
                beneficiario_tipo_identificacion: '',
                beneficiario_numero_identificacion: '',
                beneficiario_direccion: '',
                beneficiario_email: '',
                beneficiario_telefono: '',
                beneficiario_factus_municipality_id: '',
                metodo_pago: 'efectivo',
                numero_comprobante: '',
              })}
              className="flex-1 btn-pos btn-secondary"
              disabled={registrarMutation.isLoading}
            >
              Limpiar
            </button>
            <button
              type="submit"
              disabled={
                registrarMutation.isLoading ||
                !!modalConfirmar ||
                !formData.monto ||
                !formData.categoria ||
                formData.concepto.trim().length < 5 ||
                (tipoMovimiento === 'egreso' && !proveedorDatosCompletos)
              }
              className="flex-1 btn-pos btn-primary disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {registrarMutation.isLoading ? 'Registrando...' : (
                <>
                  <Plus className="w-5 h-5" />
                  Revisar y registrar
                </>
              )}
            </button>
          </div>
        </form>
      </div>

      {modalConfirmar && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center z-[100] p-4"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget && !registrarMutation.isLoading) {
              setModalConfirmar(null);
            }
          }}
        >
          <div
            className="modal-panel max-w-lg w-full shadow-xl"
            role="dialog"
            aria-modal="true"
            aria-labelledby="confirmar-tesoreria-titulo"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="p-6">
              <h3
                id="confirmar-tesoreria-titulo"
                className="text-xl font-bold text-slate-900 flex items-center gap-2 mb-1"
              >
                <Vault className="w-6 h-6 text-primary-600 shrink-0" />
                Confirmar movimiento en tesorería
              </h3>
              <p className="text-sm text-slate-600 mb-4">
                Revisa los datos. Al aceptar, el movimiento quedará registrado en la sede activa.
              </p>

              {modalConfirmar.monto > 1_000_000 && (
                <div className="mb-4 rounded-lg border-2 border-amber-400 bg-amber-50 px-3 py-2 text-sm text-amber-950 flex gap-2 items-start">
                  <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5" />
                  <span>
                    <strong>Monto elevado:</strong> ${formatCurrency(modalConfirmar.monto)}. Verifica que sea
                    correcto antes de confirmar.
                  </span>
                </div>
              )}

              <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 mb-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                  Resumen
                </p>
                <dl className="space-y-2 text-sm">
                  {modalConfirmar.resumen.map((row) => (
                    <div key={row.label} className="grid grid-cols-[minmax(0,7.5rem)_1fr] gap-x-3 gap-y-1">
                      <dt className="text-slate-500 font-medium">{row.label}</dt>
                      <dd className="text-slate-900 break-words">{row.value}</dd>
                    </div>
                  ))}
                </dl>
              </div>

              <div className="flex flex-col-reverse sm:flex-row gap-3 mt-6 pt-4 border-t border-slate-200">
                <button
                  type="button"
                  className="flex-1 btn-pos btn-secondary"
                  disabled={registrarMutation.isLoading}
                  onClick={() => setModalConfirmar(null)}
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  className="flex-1 btn-pos btn-primary flex items-center justify-center gap-2"
                  disabled={registrarMutation.isLoading}
                  onClick={() => {
                    const payload = modalConfirmar.payload;
                    setModalConfirmar(null);
                    registrarMutation.mutate(payload);
                  }}
                >
                  {registrarMutation.isLoading ? 'Registrando…' : 'Aceptar y registrar'}
                </button>
              </div>
              <p className="text-center text-xs text-slate-400 mt-3">
                Tecla <kbd className="px-1 rounded bg-slate-200">Esc</kbd> para cancelar
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ==================== HISTORIAL ====================
function Historial() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [consolidarTodas, setConsolidarTodas] = useState(false);
  const showConsolidar = user?.rol === 'gerente' || user?.rol === 'contador';
  const scopeParams = showConsolidar && consolidarTodas ? { consolidar_todas: true } : {};

  const [filtros, setFiltros] = useState({
    tipo: '',
    fecha_desde: '',
    fecha_hasta: '',
  });
  const [busqueda, setBusqueda] = useState('');
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [movEliminar, setMovEliminar] = useState<MovimientoTesoreria | null>(null);
  const [docPreview, setDocPreview] = useState<{
    blobUrl: string;
    title: string;
    fileName: string;
    mime: string;
  } | null>(null);

  const cerrarDocPreview = () => {
    setDocPreview((prev) => {
      if (prev?.blobUrl) URL.revokeObjectURL(prev.blobUrl);
      return null;
    });
  };

  const abrirDocPreview = (next: {
    blobUrl: string;
    title: string;
    fileName: string;
    mime: string;
  }) => {
    setDocPreview((prev) => {
      if (prev?.blobUrl) URL.revokeObjectURL(prev.blobUrl);
      return next;
    });
  };

  const abrirComprobantePreview = async (mov: MovimientoTesoreria) => {
    try {
      const { blob, filename } = await tesoreriaApi.obtenerComprobanteEgresoPdf(mov.id);
      abrirDocPreview({
        blobUrl: URL.createObjectURL(blob),
        title: `Comprobante de egreso · ${mov.beneficiario || mov.concepto}`,
        fileName: filename,
        mime: blob.type || 'application/pdf',
      });
    } catch {
      setFeedback({
        type: 'error',
        message: 'No se pudo abrir el comprobante de egreso.',
      });
    }
  };

  const abrirFacturaPreview = async (mov: MovimientoTesoreria) => {
    try {
      const { blob, filename, mime } = await reportesApi.obtenerFacturaSoporteGastoBlob(
        'tesoreria',
        mov.id,
      );
      abrirDocPreview({
        blobUrl: URL.createObjectURL(blob),
        title: mov.factura_soporte_nombre || filename || 'Factura de compra',
        fileName: filename,
        mime,
      });
    } catch {
      setFeedback({
        type: 'error',
        message: 'No se pudo abrir la factura adjunta.',
      });
    }
  };

  const { data: movimientosRaw, isLoading } = useQuery({
    queryKey: ['tesoreria-movimientos', filtros, consolidarTodas],
    queryFn: () =>
      tesoreriaApi.listarMovimientos({
        tipo: filtros.tipo || undefined,
        fecha_desde: filtros.fecha_desde || undefined,
        fecha_hasta: filtros.fecha_hasta || undefined,
        limit: 100,
        solo_activos: false,
        ...scopeParams,
      }),
  });

  const anularMutation = useMutation({
    mutationFn: (id: string) => tesoreriaApi.anularMovimiento(id, scopeParams),
    onSuccess: () => {
      setMovEliminar(null);
      setFeedback({
        type: 'success',
        message:
          'Movimiento anulado. El saldo y el conteo de efectivo vuelven como antes de ese registro. Puedes cargar el movimiento de nuevo si lo necesitas.',
      });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-movimientos'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-saldo'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-resumen'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-desglose'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-desglose-efectivo'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-movimientos-recientes'] });
      queryClient.invalidateQueries({ queryKey: ['tesoreria-inventario-disponible'] });
    },
    onError: (error: unknown) => {
      const msg =
        (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'No fue posible anular el movimiento.';
      setFeedback({ type: 'error', message: msg });
    },
  });

  // Filtrar por búsqueda de texto (en frontend)
  const movimientos = movimientosRaw?.filter(mov => {
    if (!busqueda) return true;
    const searchLower = busqueda.toLowerCase();
    return (
      mov.concepto.toLowerCase().includes(searchLower) ||
      (mov.numero_comprobante && mov.numero_comprobante.toLowerCase().includes(searchLower)) ||
      (mov.beneficiario && mov.beneficiario.toLowerCase().includes(searchLower)) ||
      (mov.beneficiario_numero_identificacion &&
        mov.beneficiario_numero_identificacion.toLowerCase().includes(searchLower))
    );
  });

  // Función para exportar a Excel
  const exportarExcel = async () => {
    if (!movimientos || movimientos.length === 0) {
      setFeedback({ type: 'error', message: 'No hay movimientos para exportar.' });
      return;
    }

    try {
      const XLSX = await import('xlsx');

      // Preparar datos para Excel
      const datosExcel = movimientos.map(mov => ({
        'Fecha y hora': formatDateTimeShort(mov.fecha_movimiento),
        'ID (soporte)': mov.id,
        'Tipo': mov.tipo === 'ingreso' ? 'Ingreso' : 'Egreso',
        'Categoría': mov.categoria_ingreso || mov.categoria_egreso || 'N/A',
        'Beneficiario': mov.beneficiario || '',
        'Tipo identificación': mov.beneficiario_tipo_identificacion || '',
        'No. identificación': mov.beneficiario_numero_identificacion || '',
        'Dirección proveedor': mov.beneficiario_direccion || '',
        'Correo proveedor': mov.beneficiario_email || '',
        'Teléfono proveedor': mov.beneficiario_telefono || '',
        'Municipio Factus proveedor': mov.beneficiario_factus_municipality_id ?? '',
        'Concepto': mov.concepto,
        'Método de Pago': mov.metodo_pago,
        'Monto': mov.monto,
        'Estado': mov.anulado ? 'Anulado' : 'Vigente',
        'Número Comprobante': mov.numero_comprobante || '',
      }));

      // Crear libro y hoja
      const ws = XLSX.utils.json_to_sheet(datosExcel);
      const wb = XLSX.utils.book_new();
      XLSX.utils.book_append_sheet(wb, ws, 'Movimientos');

      // Generar nombre de archivo con fecha
      const fechaHoy = new Date().toISOString().split('T')[0];
      const nombreArchivo = `Tesoreria_Movimientos_${fechaHoy}.xlsx`;

      // Descargar
      XLSX.writeFile(wb, nombreArchivo);
      setFeedback({ type: 'success', message: 'Archivo Excel exportado correctamente.' });
    } catch (error) {
      console.error('Error exportando Excel:', error);
      setFeedback({ type: 'error', message: 'No fue posible exportar el archivo Excel.' });
    }
  };

  return (
    <div>
      <div className="section-card p-5 sm:p-6 mb-6">
        <h3 className="text-2xl font-bold text-slate-900 mb-4 flex items-center gap-2">
          <Search className="w-6 h-6 text-primary-600" />
          Filtros
        </h3>

        {showConsolidar && (
          <label className="flex items-center gap-2 text-sm text-slate-700 mb-4 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={consolidarTodas}
              onChange={(e) => setConsolidarTodas(e.target.checked)}
              className="rounded border-slate-300"
            />
            Incluir todas las sedes
          </label>
        )}
        
        {/* Búsqueda de texto */}
        <div className="mb-4">
          <label className="block text-sm font-medium text-slate-700 mb-2 flex items-center gap-1">
            <Search className="w-4 h-4" />
            Buscar en concepto, beneficiario, no. identificación o número de comprobante
          </label>
          <input
            type="text"
            value={busqueda}
            onChange={(e) => setBusqueda(e.target.value)}
            className="input-pos"
            placeholder="Ej: nómina, factura 123, cheque 456..."
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-2">
              Tipo
            </label>
            <select
              value={filtros.tipo}
              onChange={(e) => setFiltros({ ...filtros, tipo: e.target.value })}
              className="input-pos"
            >
              <option value="">Todos</option>
              <option value="ingreso">Ingresos</option>
              <option value="egreso">Egresos</option>
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-2">
              Desde
            </label>
            <input
              type="date"
              value={filtros.fecha_desde}
              onChange={(e) => setFiltros({ ...filtros, fecha_desde: e.target.value })}
              className="input-pos"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-2">
              Hasta
            </label>
            <input
              type="date"
              value={filtros.fecha_hasta}
              onChange={(e) => setFiltros({ ...filtros, fecha_hasta: e.target.value })}
              className="input-pos"
            />
          </div>
        </div>
      </div>

      <div className="section-card p-5 sm:p-6">
        {feedback && (
          <div
            className={`mb-4 rounded-lg border p-3 text-sm ${
              feedback.type === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : 'bg-red-50 border-red-200 text-red-800'
            }`}
          >
            {feedback.message}
          </div>
        )}

        <div className="flex justify-between items-center mb-4">
          <h3 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <FileText className="w-7 h-7 text-primary-600" />
            Historial de Movimientos
          </h3>
          <button
            onClick={exportarExcel}
            className="btn-corporate-primary px-4 flex items-center gap-2"
            disabled={!movimientos || movimientos.length === 0}
          >
            <Download className="w-5 h-5" />
            Exportar a Excel
          </button>
        </div>

        {isLoading ? (
          <LoadingSpinner message="Cargando historial de movimientos..." />
        ) : movimientos && movimientos.length > 0 ? (
          <div className="table-shell">
            <table className="table-enterprise table-fixed w-full">
              <colgroup>
                <col className="w-[9.5rem]" />
                <col className="w-[7.25rem]" />
                <col />
                <col className="w-[5.75rem]" />
                <col className="w-[9rem]" />
                <col className="w-[13.5rem]" />
              </colgroup>
              <thead>
                <tr>
                  <th>Fecha y hora</th>
                  <th>Tipo</th>
                  <th>Concepto</th>
                  <th>Estado</th>
                  <th className="table-enterprise-col-monto">Monto</th>
                  <th className="table-enterprise-col-actions">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {movimientos.map((mov) => (
                  <tr
                    key={mov.id}
                    className={mov.anulado ? 'opacity-60 bg-slate-50/80' : undefined}
                  >
                    <td className="text-sm text-slate-600 whitespace-nowrap align-top">
                      <div>{formatDateShort(mov.fecha_movimiento)}</div>
                      <div className="text-xs text-slate-400 font-normal">
                        {formatTime(mov.fecha_movimiento)}
                      </div>
                    </td>
                    <td className="align-middle">
                      <span className={`px-2 py-1 rounded text-xs font-semibold inline-flex items-center gap-1 ${
                        mov.tipo === 'ingreso'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-red-100 text-red-800'
                      }`}>
                        {mov.tipo === 'ingreso' ? (
                          <><ArrowDownCircle className="w-3 h-3 shrink-0" /> Ingreso</>
                        ) : (
                          <><ArrowUpCircle className="w-3 h-3 shrink-0" /> Egreso</>
                        )}
                      </span>
                    </td>
                    <td className="text-sm text-slate-900 break-words min-w-0">
                      <span className={mov.anulado ? 'line-through text-slate-500' : ''}>
                        {mov.beneficiario ? (
                          <>
                            <span className="font-medium block">{mov.beneficiario}</span>
                            {mov.beneficiario_tipo_identificacion ? (
                              <span className="text-xs text-slate-500 block">
                                {mov.beneficiario_tipo_identificacion}
                                {mov.beneficiario_numero_identificacion
                                  ? ` · ${mov.beneficiario_numero_identificacion}`
                                  : ''}
                              </span>
                            ) : mov.beneficiario_numero_identificacion ? (
                              <span className="text-xs text-slate-500 block">
                                {mov.beneficiario_numero_identificacion}
                              </span>
                            ) : null}
                            <span className="text-slate-700 block mt-0.5">{mov.concepto}</span>
                          </>
                        ) : (
                          mov.concepto
                        )}
                      </span>
                    </td>
                    <td className="text-sm align-middle">
                      {mov.anulado ? (
                        <span className="text-amber-800 font-semibold text-xs">Anulado</span>
                      ) : (
                        <span className="text-emerald-700 font-medium text-xs">Vigente</span>
                      )}
                    </td>
                    <td
                      className={`table-enterprise-col-monto text-lg font-bold align-middle ${
                        mov.anulado ? 'text-slate-500' : mov.tipo === 'ingreso' ? 'text-green-600' : 'text-red-600'
                      }`}
                    >
                      {mov.tipo === 'ingreso' ? '+' : '-'}${formatCurrency(Math.abs(mov.monto))}
                    </td>
                    <td className="table-enterprise-col-actions align-middle">
                      <div className="flex flex-col sm:flex-row flex-wrap gap-1 justify-end items-end sm:items-center">
                        {mov.tipo === 'egreso' && !mov.anulado && (
                          <button
                            type="button"
                            onClick={() => abrirComprobantePreview(mov)}
                            className="btn-chip border-red-300 bg-red-50 text-red-700 hover:bg-red-100 px-3 py-1 inline-flex items-center gap-1"
                            title="Ver comprobante de egreso"
                          >
                            <Eye className="w-3 h-3" />
                            Comprobante
                          </button>
                        )}
                        {mov.tipo === 'egreso' && !mov.anulado && (
                          <label
                            className="btn-chip border-slate-300 bg-white text-slate-800 hover:bg-slate-50 px-3 py-1 inline-flex items-center gap-1 cursor-pointer"
                            title="Adjuntar factura de compra del proveedor (PDF o imagen)"
                          >
                            <FileUp className="w-3 h-3" />
                            {mov.tiene_factura_soporte ? 'Cambiar factura' : 'Factura compra'}
                            <input
                              type="file"
                              className="hidden"
                              accept=".pdf,image/jpeg,image/png,image/webp"
                              onChange={async (e) => {
                                const file = e.target.files?.[0];
                                e.target.value = '';
                                if (!file) return;
                                try {
                                  await tesoreriaApi.adjuntarFacturaSoporte(
                                    mov.id,
                                    file,
                                    mov.numero_comprobante || undefined,
                                  );
                                  setFeedback({
                                    type: 'success',
                                    message:
                                      'Factura de compra adjunta. El contador puede verla en Contador → Gastos.',
                                  });
                                  queryClient.invalidateQueries({ queryKey: ['tesoreria-movimientos'] });
                                  queryClient.invalidateQueries({ queryKey: ['tesoreria-movimientos-recientes'] });
                                  queryClient.invalidateQueries({ queryKey: ['reportes-gastos-periodo'] });
                                } catch (err: any) {
                                  setFeedback({
                                    type: 'error',
                                    message:
                                      err?.response?.data?.detail ||
                                      err?.message ||
                                      'No se pudo adjuntar la factura.',
                                  });
                                }
                              }}
                            />
                          </label>
                        )}
                        {mov.tipo === 'egreso' && mov.tiene_factura_soporte && (
                          <button
                            type="button"
                            className="btn-chip border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 px-3 py-1 inline-flex items-center gap-1"
                            title={mov.factura_soporte_nombre || 'Ver factura adjunta'}
                            onClick={() => abrirFacturaPreview(mov)}
                          >
                            <Eye className="w-3 h-3" />
                            Ver factura
                          </button>
                        )}
                        {!mov.anulado && (
                          <button
                            type="button"
                            onClick={() => setMovEliminar(mov)}
                            className="btn-chip border-slate-300 bg-white text-slate-800 hover:bg-red-50 hover:border-red-300 hover:text-red-800 px-3 py-1 inline-flex items-center gap-1"
                            title="Anular movimiento y revertir saldo"
                          >
                            <Trash2 className="w-3 h-3" />
                            Eliminar
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-center text-slate-500 py-8">No hay movimientos para mostrar</p>
        )}
      </div>

      {movEliminar && (
        <div
          className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center z-[100] p-4"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget && !anularMutation.isLoading) setMovEliminar(null);
          }}
        >
          <div
            className="modal-panel max-w-md w-full shadow-xl"
            role="dialog"
            aria-modal="true"
            aria-labelledby="eliminar-tesoreria-titulo"
            onClick={(ev) => ev.stopPropagation()}
          >
            <div className="p-6">
              <h3
                id="eliminar-tesoreria-titulo"
                className="text-lg font-bold text-slate-900 flex items-center gap-2 mb-2"
              >
                <AlertTriangle className="w-6 h-6 text-amber-600 shrink-0" />
                ¿Eliminar este movimiento?
              </h3>
              <p className="text-sm text-slate-600 mb-3">
                Se <strong>anulará</strong> el registro (no se borra del historial). El{' '}
                <strong>saldo de tesorería</strong> y el <strong>conteo de efectivo por billetes</strong>{' '}
                volverán al estado de <strong>antes</strong> de este movimiento. Luego puedes registrarlo de
                nuevo con los datos correctos.
              </p>
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-sm mb-4">
                <p className="font-semibold text-slate-800">
                  {movEliminar.tipo === 'ingreso' ? 'Ingreso' : 'Egreso'} · $
                  {formatCurrency(Math.abs(movEliminar.monto))}
                </p>
                <p className="text-slate-600 mt-1">{movEliminar.concepto}</p>
              </div>
              <div className="flex flex-col-reverse sm:flex-row gap-3">
                <button
                  type="button"
                  className="flex-1 btn-pos btn-secondary"
                  disabled={anularMutation.isLoading}
                  onClick={() => setMovEliminar(null)}
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  className="flex-1 btn-pos btn-primary bg-red-600 border-red-600 hover:bg-red-700"
                  disabled={anularMutation.isLoading}
                  onClick={() => anularMutation.mutate(movEliminar.id)}
                >
                  {anularMutation.isLoading ? 'Procesando…' : 'Sí, anular movimiento'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {docPreview && (
        <div
          className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="doc-preview-titulo"
          onClick={(e) => {
            if (e.target === e.currentTarget) cerrarDocPreview();
          }}
        >
          <div className="bg-white rounded-xl shadow-2xl max-w-5xl w-full max-h-[92vh] flex flex-col overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-200 bg-slate-50">
              <h4
                id="doc-preview-titulo"
                className="font-bold text-slate-900 flex items-center gap-2 text-sm sm:text-base min-w-0 pr-2"
              >
                <FileText className="w-5 h-5 text-primary-600 shrink-0" />
                <span className="truncate">{docPreview.title}</span>
              </h4>
              <div className="flex items-center gap-2 shrink-0">
                <a
                  href={docPreview.blobUrl}
                  download={docPreview.fileName}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-100"
                >
                  <Download className="w-4 h-4" />
                  Descargar
                </a>
                <button
                  type="button"
                  onClick={cerrarDocPreview}
                  className="p-2 rounded-lg hover:bg-slate-200 text-slate-600"
                  aria-label="Cerrar"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>
            <div className="flex-1 min-h-0 bg-slate-100 flex flex-col">
              {docPreview.mime.startsWith('image/') ? (
                <div className="overflow-auto p-4 flex justify-center">
                  <img
                    src={docPreview.blobUrl}
                    alt={docPreview.title}
                    className="max-w-full max-h-[75vh] object-contain rounded shadow"
                  />
                </div>
              ) : (
                <iframe
                  title={docPreview.title}
                  src={docPreview.blobUrl}
                  className="w-full flex-1 min-h-[70vh] border-0"
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}


