import { useEffect, useState } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { useBrand } from '../contexts/BrandContext';
import { useLocation, useNavigate } from 'react-router-dom';
import BranchSelector from '../components/BranchSelector';
import BranchGateModal from '../components/BranchGateModal';
import AccessRestrictedModal from '../components/AccessRestrictedModal';
import apiClient from '../api/client';
import type { Usuario } from '../types';
import { isGerente, isGerenteOrAdmin } from '../utils/roles';
import { entraModulo } from '../utils/modulos';
import { formatDateShort } from '../utils/formatDate';
import {
  ClipboardList,
  Wallet,
  DollarSign,
  Vault,
  BarChart3,
  Users,
  LogOut,
  CheckCircle2,
  Shield,
  LifeBuoy,
  MessageSquareHeart,
  CalendarClock,
  FileStack,
  BookUser,
  FileSpreadsheet,
  Megaphone,
  Banknote,
} from 'lucide-react';
const WIZARD_KEY = 'cdasoft_sedes_wizard_dismissed';

export default function Dashboard() {
  const { user, logout, getLogoutRedirectPath } = useAuth();
  const brand = useBrand();
  const navigate = useNavigate();
  const location = useLocation();
  const [wizardNombre, setWizardNombre] = useState('');
  const [wizardBusy, setWizardBusy] = useState(false);
  const [wizardError, setWizardError] = useState<string | null>(null);
  const [showExogenaBlockedModal, setShowExogenaBlockedModal] = useState(false);
  const [showSarlaftBlockedModal, setShowSarlaftBlockedModal] = useState(false);
  const [showNominaBlockedModal, setShowNominaBlockedModal] = useState(false);

  const tenantUser: Usuario | null =
    user && 'tenant_id' in user ? (user as Usuario) : null;
  const exogenaEnabled = Boolean(tenantUser?.tenant_exogena_enabled);
  const sarlaftEnabled = Boolean(tenantUser?.tenant_sarlaft_enabled);
  const nominaEnabled = Boolean(tenantUser?.tenant_nomina_enabled);
  const canOpenSarlaft =
    tenantUser?.rol === 'oficial_cumplimiento' || isGerenteOrAdmin(tenantUser?.rol);
  const canAccessAdminFinanceModules =
    tenantUser?.rol === 'contador' || isGerenteOrAdmin(tenantUser?.rol);
  const extras = tenantUser?.modulos_extra;
  const puede = (modulo: 'recepcion' | 'caja' | 'agendamiento' | 'calidad' | 'reportes') =>
    entraModulo(tenantUser?.rol, extras, modulo);

  useEffect(() => {
    const navState = location.state as {
      exogenaLocked?: boolean;
      sarlaftLocked?: boolean;
      nominaLocked?: boolean;
    } | null;
    if (navState?.exogenaLocked) {
      setShowExogenaBlockedModal(true);
      navigate(location.pathname, { replace: true, state: null });
      return;
    }
    if (navState?.sarlaftLocked) {
      setShowSarlaftBlockedModal(true);
      navigate(location.pathname, { replace: true, state: null });
      return;
    }
    if (navState?.nominaLocked) {
      setShowNominaBlockedModal(true);
      navigate(location.pathname, { replace: true, state: null });
    }
  }, [location.pathname, location.state, navigate]);

  const showSedesWizard =
    !!tenantUser &&
    isGerente(tenantUser.rol) &&
    tenantUser.sucursales?.length === 1 &&
    tenantUser.sucursales[0].nombre === 'Sede principal' &&
    !localStorage.getItem(WIZARD_KEY);

  const handleLogout = () => {
    const redirectPath = getLogoutRedirectPath();
    logout();
    navigate(redirectPath);
  };

  const formatDate = (iso?: string | null): string => {
    if (!iso) return '';
    return formatDateShort(iso);
  };

  const planLabel = (code?: string | null): string => {
    const c = (code || '').trim().toLowerCase();
    if (c === 'demo') return 'Plan demo';
    if (c === 'basico') return 'Plan básico';
    if (c === 'emprendedor') return 'Plan emprendedor';
    if (c === 'empresa') return 'Plan Empresa';
    return c ? `Plan ${c}` : 'Plan activo';
  };

  const platformCardTitle = (): string => {
    const tb = tenantUser?.tenant_billing;
    if (!tb) return 'Operativo';
    const st = (tb.subscription_status || '').trim().toLowerCase();
    if (st === 'trial' || (tb.plan_actual || '').toLowerCase() === 'demo') {
      const end = formatDate(tb.demo_ends_at);
      return end ? `Plan demo · vence ${end}` : 'Plan demo activo';
    }
    if (st === 'soft_grace') {
      const end = formatDate(tb.soft_grace_ends_at);
      return end ? `En gracia · hasta ${end}` : 'En gracia temporal';
    }
    if (st === 'active') {
      const name = planLabel(tb.plan_actual);
      const end = formatDate(tb.plan_ends_at);
      return end ? `${name} · activo hasta ${end}` : `${name} activo`;
    }
    if (st === 'past_due') return 'Pago vencido';
    if (st === 'locked' || st === 'pending_plan') return 'Sin plan activo';
    return 'Operativo';
  };

  const platformCardSubtitle = (): string => {
    const tb = tenantUser?.tenant_billing;
    if (!tb) return 'Estado de la plataforma';
    const st = (tb.subscription_status || '').trim().toLowerCase();
    if (st === 'trial' || (tb.plan_actual || '').toLowerCase() === 'demo') return 'Estado del plan';
    if (st === 'active') return 'Licencia vigente';
    if (st === 'soft_grace') return 'Periodo de gracia';
    if (st === 'past_due' || st === 'locked' || st === 'pending_plan') return 'Acción requerida';
    return 'Estado del plan';
  };

  return (
    <div className="app-shell">
      <BranchGateModal />
      {/* Header */}
      <header className="app-header">
        <div className="app-header-inner">
          <div className="flex items-center gap-4">
            <img 
              src={brand.logoSrc}
              alt={brand.nombreComercial}
              className="h-12 sm:h-14 rounded-xl shrink-0"
            />
            <div className="min-w-0">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Panel de operación</p>
              <p className="text-lg sm:text-2xl font-bold text-slate-900 leading-tight break-words">{brand.nombreComercial}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 sm:gap-4 flex-wrap justify-end min-w-0">
            <BranchSelector />
            <div className="app-user-chip min-w-0">
              <div className="text-right min-w-0">
                <p className="text-sm font-medium text-slate-900 truncate max-w-[9rem] sm:max-w-[14rem]">{user?.nombre_completo}</p>
                <p className="text-xs text-slate-500 capitalize truncate">{user?.rol}</p>
              </div>
            </div>
            <button
              onClick={handleLogout}
              className="px-3 sm:px-4 btn-corporate-danger flex items-center gap-2"
            >
              <LogOut className="w-4 h-4 shrink-0" />
              Salir
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="app-main">
        {showSedesWizard && tenantUser?.sucursales?.[0] && (
          <div className="mb-6 rounded-2xl border border-primary-200 bg-primary-50/80 p-5 animate-fade-in">
            <h3 className="text-lg font-semibold text-slate-900 mb-1">Configura el nombre de tu sede</h3>
            <p className="text-sm text-slate-600 mb-3">
              Personaliza cómo aparecerá tu sede principal en reportes y operación (opcional).
            </p>
            <div className="flex flex-col sm:flex-row gap-2 sm:items-center">
              <input
                type="text"
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                placeholder="Ej. Centro / Chía / Av. Caracas"
                value={wizardNombre}
                onChange={(e) => setWizardNombre(e.target.value)}
              />
              <button
                type="button"
                className="px-4 py-2 rounded-lg bg-primary-600 text-white text-sm font-medium disabled:opacity-50"
                disabled={wizardBusy || wizardNombre.trim().length < 2}
                onClick={async () => {
                  setWizardError(null);
                  setWizardBusy(true);
                  try {
                    await apiClient.patch(`/sucursales/${tenantUser.sucursales![0].id}`, {
                      nombre: wizardNombre.trim(),
                    });
                    localStorage.setItem(WIZARD_KEY, '1');
                    window.location.reload();
                  } catch (e: any) {
                    setWizardError(e?.response?.data?.detail || 'No se pudo guardar');
                  } finally {
                    setWizardBusy(false);
                  }
                }}
              >
                Guardar
              </button>
              <button
                type="button"
                className="px-4 py-2 text-sm text-slate-600"
                onClick={() => {
                  localStorage.setItem(WIZARD_KEY, '1');
                  window.location.reload();
                }}
              >
                Omitir
              </button>
            </div>
            {wizardError && <p className="text-sm text-red-600 mt-2">{wizardError}</p>}
          </div>
        )}

        <div className="mb-8 animate-fade-in">
          <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 mb-2 break-words">
            Bienvenido, {user?.nombre_completo}
          </h2>
          <p className="text-slate-600">Selecciona un módulo para comenzar tu operación.</p>
        </div>

        {/* Módulos principales */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          
          {/* Módulo Recepción */}
          {puede('recepcion') && (
            <button
              onClick={() => navigate('/recepcion')}
              className="card-pos text-left group animate-fade-in"
            >
              <div className="module-tile-icon">
                <ClipboardList className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Recepción</h3>
              <p className="text-slate-600 text-sm">
                {user?.rol === 'inspector'
                  ? 'Consultar los vehículos registrados de tu sede'
                  : 'Registrar vehículos y clientes para inspección RTM'}
              </p>
            </button>
          )}

          {puede('agendamiento') && (
            <button
              onClick={() => navigate('/agendamiento')}
              className="card-pos text-left group animate-fade-in animate-delay-100"
            >
              <div className="module-tile-icon">
                <CalendarClock className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Agendamiento</h3>
              <p className="text-slate-600 text-sm">
                Gestionar citas por link público y control de check-in
              </p>
            </button>
          )}

          {/* Módulo Caja */}
          {puede('caja') && (
            <button
              onClick={() => navigate('/caja')}
              className="card-pos text-left group animate-fade-in animate-delay-100"
            >
              <div className="module-tile-icon">
                <Wallet className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Caja</h3>
              <p className="text-slate-600 text-sm">
                Cobrar servicios, apertura y cierre de caja
              </p>
            </button>
          )}

          {/* Módulo Administración */}
          {canAccessAdminFinanceModules && (
            <>
              <button
                onClick={() => navigate('/tarifas')}
                className="card-pos text-left group animate-fade-in animate-delay-200"
              >
                <div className="module-tile-icon">
                  <DollarSign className="w-8 h-8" />
                </div>
                <h3 className="text-xl font-bold text-slate-900 mb-2">Tarifas</h3>
                <p className="text-slate-600 text-sm">
                  Gestionar tarifas RTM y comisiones SOAT
                </p>
              </button>

              <button
                onClick={() => navigate('/proveedores-catalogo')}
                className="card-pos text-left group animate-fade-in animate-delay-200"
              >
                <div className="module-tile-icon">
                  <BookUser className="w-8 h-8" />
                </div>
                <h3 className="text-xl font-bold text-slate-900 mb-2">Proveedores</h3>
                <p className="text-slate-600 text-sm">
                  Catálogo para egresos y documento soporte (RUT / Factus)
                </p>
              </button>

              <button
                onClick={() => navigate('/tesoreria')}
                className="card-pos text-left group animate-fade-in animate-delay-300"
              >
                <div className="module-tile-icon">
                  <Vault className="w-8 h-8" />
                </div>
                <h3 className="text-xl font-bold text-slate-900 mb-2">Tesorería</h3>
                <p className="text-slate-600 text-sm">
                  Caja Fuerte - Gestión centralizada del dinero
                </p>
              </button>

              {isGerenteOrAdmin(user?.rol) && (
                <button
                  onClick={() => {
                    if (!nominaEnabled) {
                      setShowNominaBlockedModal(true);
                      return;
                    }
                    navigate('/nomina');
                  }}
                  className="card-pos text-left group animate-fade-in animate-delay-300"
                >
                  <div className="module-tile-icon">
                    <Banknote className="w-8 h-8" />
                  </div>
                  <h3 className="text-xl font-bold text-slate-900 mb-2">Nómina</h3>
                  <p className="text-slate-600 text-sm">
                    Trabajadores, liquidación del mes y desprendibles
                  </p>
                </button>
              )}

              <button
                onClick={() => {
                  if (!exogenaEnabled) {
                    setShowExogenaBlockedModal(true);
                    return;
                  }
                  navigate('/contador');
                }}
                className="card-pos text-left group animate-fade-in animate-delay-300"
              >
                <div className="module-tile-icon">
                  <FileSpreadsheet className="w-8 h-8" />
                </div>
                <h3 className="text-xl font-bold text-slate-900 mb-2">Contador</h3>
                <p className="text-slate-600 text-sm">
                  Exógena y procesos contables del CDA
                </p>
              </button>

              <button
                onClick={() => navigate('/reportes')}
                className="card-pos text-left group animate-fade-in"
              >
                <div className="module-tile-icon">
                  <BarChart3 className="w-8 h-8" />
                </div>
                <h3 className="text-xl font-bold text-slate-900 mb-2">Reportes</h3>
                <p className="text-slate-600 text-sm">
                  Ver reportes de cajas, inspecciones y finanzas
                </p>
              </button>

            </>
          )}

          {puede('reportes') && !canAccessAdminFinanceModules && (
            <button
              onClick={() => navigate('/reportes')}
              className="card-pos text-left group animate-fade-in"
            >
              <div className="module-tile-icon">
                <BarChart3 className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Reportes</h3>
              <p className="text-slate-600 text-sm">
                Ver reportes de la sede. El consolidado de la marca sigue en gerencia y contabilidad.
              </p>
            </button>
          )}

          {isGerenteOrAdmin(user?.rol) && (
            <button
              onClick={() => navigate('/organizacion')}
              className="card-pos text-left group animate-fade-in animate-delay-100"
            >
              <div className="module-tile-icon">
                <Users className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Sedes y usuarios</h3>
              <p className="text-slate-600 text-sm">
                Gestión de sedes y usuarios del CDA
              </p>
            </button>
          )}

          {(isGerenteOrAdmin(user?.rol) || user?.rol === 'comercial') && (
            <button
              onClick={() => navigate('/comunicaciones')}
              className="card-pos text-left group animate-fade-in animate-delay-200"
            >
              <div className="module-tile-icon">
                <Megaphone className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Comunicaciones</h3>
              <p className="text-slate-600 text-sm">
                Campañas por correo y, si el CDA lo tiene, WhatsApp. Vencimientos, inactivos o lista Excel.
              </p>
            </button>
          )}

          {puede('calidad') && (
            <button
              onClick={() => navigate('/calidad')}
              className="card-pos text-left group animate-fade-in animate-delay-200"
            >
              <div className="module-tile-icon">
                <MessageSquareHeart className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">Calidad</h3>
              <p className="text-slate-600 text-sm">
                Seguimiento de encuestas de satisfacción y comentarios de clientes
              </p>
            </button>
          )}

          {canOpenSarlaft && (
            <button
              onClick={() => {
                if (!sarlaftEnabled) {
                  setShowSarlaftBlockedModal(true);
                  return;
                }
                navigate('/sarlaft');
              }}
              className="card-pos text-left group animate-fade-in animate-delay-300"
            >
              <div className="module-tile-icon">
                <Shield className="w-8 h-8" />
              </div>
              <h3 className="text-xl font-bold text-slate-900 mb-2">SARLAFT</h3>
              <p className="text-slate-600 text-sm">
                Captura de casos de cumplimiento y trazabilidad de riesgo
              </p>
            </button>
          )}

          <button
            onClick={() => navigate('/soporte')}
            className="card-pos text-left group animate-fade-in animate-delay-200"
          >
            <div className="module-tile-icon">
              <LifeBuoy className="w-8 h-8" />
            </div>
            <h3 className="text-xl font-bold text-slate-900 mb-2">Soporte</h3>
            <p className="text-slate-600 text-sm">
              Reportar incidentes y hacer seguimiento a solicitudes del CDA
            </p>
          </button>

          <button
            onClick={() => navigate('/documentos')}
            className="card-pos text-left group animate-fade-in animate-delay-200"
          >
            <div className="module-tile-icon">
              <FileStack className="w-8 h-8" />
            </div>
            <h3 className="text-xl font-bold text-slate-900 mb-2">Documentos</h3>
            <p className="text-slate-600 text-sm">
              Biblioteca de archivos del CDA: carga, consulta y descarga segura
            </p>
          </button>
        </div>

        {/* Info rápida: mismo destino /suscripcion que los avisos al terminar el demo o la gracia */}
        <div className="mt-8 grid grid-cols-1 md:grid-cols-3 gap-4 animate-fade-in">
          <div className="section-card p-5 flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center">
              <CheckCircle2 className="w-6 h-6" />
            </div>
            <div>
              <p className="text-sm text-slate-500 font-medium">{platformCardSubtitle()}</p>
              <p className="text-xl font-bold text-slate-900">{platformCardTitle()}</p>
            </div>
          </div>
          <div className="section-card p-5 flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center">
              <Shield className="w-6 h-6" />
            </div>
            <div>
              <p className="text-sm text-slate-500 font-medium">Rol actual</p>
              <p className="text-xl font-bold text-slate-900 capitalize">{user?.rol}</p>
            </div>
          </div>
          {isGerente(user?.rol) && (
          <button
            type="button"
            onClick={() => navigate('/suscripcion')}
            className="text-left section-card p-5 flex items-center gap-4 hover:border-slate-300"
          >
            <div className="w-12 h-12 rounded-xl bg-brand-600 flex items-center justify-center shrink-0">
              <Wallet className="w-6 h-6 text-white" />
            </div>
            <div className="min-w-0">
              <p className="text-sm text-slate-500 font-medium">Planes y licencia</p>
              <p className="text-lg font-bold text-slate-900 leading-snug">Gestionar plan</p>
              <p className="text-xs text-slate-500 mt-1">
                Revisa planes, calcula tu valor por sedes y paga en línea de forma segura.
              </p>
            </div>
          </button>
          )}
        </div>
      </main>

      <AccessRestrictedModal
        open={showSarlaftBlockedModal}
        title="Módulo no habilitado"
        message="No tienes habilitado el módulo SARLAFT. Si deseas habilitarlo, escribe a soporte."
        badgeText="Acceso restringido"
        closeLabel="Cerrar"
        primaryLabel="Ir a soporte"
        onClose={() => setShowSarlaftBlockedModal(false)}
        onPrimaryAction={() => {
          setShowSarlaftBlockedModal(false);
          navigate('/soporte');
        }}
      />

      <AccessRestrictedModal
        open={showExogenaBlockedModal}
        title="Módulo no habilitado"
        message="No tienes habilitado el módulo de exógena. Si deseas habilitarlo, escribe a soporte."
        badgeText="Acceso restringido"
        closeLabel="Cerrar"
        primaryLabel="Ir a soporte"
        onClose={() => setShowExogenaBlockedModal(false)}
        onPrimaryAction={() => {
          setShowExogenaBlockedModal(false);
          navigate('/soporte');
        }}
      />

      <AccessRestrictedModal
        open={showNominaBlockedModal}
        title="Módulo no habilitado"
        message="No tienes habilitado el módulo de nómina. Si deseas habilitarlo, escribe a soporte."
        badgeText="Acceso restringido"
        closeLabel="Cerrar"
        primaryLabel="Ir a soporte"
        onClose={() => setShowNominaBlockedModal(false)}
        onPrimaryAction={() => {
          setShowNominaBlockedModal(false);
          navigate('/soporte');
        }}
      />

    </div>
  );
}
