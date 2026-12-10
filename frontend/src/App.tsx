import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Suspense, lazy, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { BrandProvider } from './contexts/BrandContext';
import { ToastProvider } from './contexts/ToastContext';
import ErrorBoundary from './components/ErrorBoundary';
import TenantBillingOverlays from './components/TenantBillingOverlays';
import type { AuthScope } from './types';

type TenantRole =
  | 'gerente'
  | 'administrador'
  | 'oficial_cumplimiento'
  | 'cajero'
  | 'recepcionista'
  | 'contador'
  | 'comercial'
  | 'inspector';

const Login = lazy(() => import('./pages/Login'));
const Dashboard = lazy(() => import('./pages/Dashboard'));
const Recepcion = lazy(() => import('./pages/Recepcion'));
const Caja = lazy(() => import('./pages/Caja'));
const Tarifas = lazy(() => import('./pages/Tarifas'));
const ProveedoresCatalogo = lazy(() => import('./pages/ProveedoresCatalogo'));
const Tesoreria = lazy(() => import('./pages/Tesoreria'));
const Reportes = lazy(() => import('./pages/Reportes'));
const Organizacion = lazy(() => import('./pages/Organizacion'));
const Soporte = lazy(() => import('./pages/Soporte'));
const Documentos = lazy(() => import('./pages/Documentos'));
const Nomina = lazy(() => import('./pages/Nomina'));
const Contador = lazy(() => import('./pages/Contador'));
const Sarlaft = lazy(() => import('./pages/Sarlaft'));
const SarlaftVerificarPublico = lazy(() => import('./pages/SarlaftVerificarPublico'));
const Calidad = lazy(() => import('./pages/Calidad'));
const Comunicaciones = lazy(() => import('./pages/Comunicaciones'));
const CalidadEncuesta = lazy(() => import('./pages/CalidadEncuesta'));
const Agendamiento = lazy(() => import('./pages/Agendamiento'));
const AgendarPublico = lazy(() => import('./pages/AgendarPublico'));
const ResetPassword = lazy(() => import('./pages/ResetPassword'));
const SaaSBackoffice = lazy(() => import('./pages/SaaSBackoffice'));
const Suscripcion = lazy(() => import('./pages/Suscripcion'));
const LegalDocument = lazy(() => import('./pages/LegalDocument'));

const queryClient = new QueryClient();

function RouteLoadingFallback() {
  return (
    <div className="min-h-screen flex items-center justify-center">
      <div className="text-center">
        <p className="text-gray-600">Cargando módulo...</p>
      </div>
    </div>
  );
}

function ProtectedRoute({
  children,
  requiredScope,
  requiredTenantRoles,
  extraModulo,
  requireNominaEnabled,
  requireExogenaEnabled,
  requireSarlaftEnabled,
}: {
  children: ReactNode;
  requiredScope?: AuthScope;
  requiredTenantRoles?: TenantRole[];
  /** Si el rol no entra, sí entra quien tenga este módulo sumado. */
  extraModulo?: 'recepcion' | 'caja' | 'agendamiento' | 'calidad' | 'reportes';
  requireNominaEnabled?: boolean;
  requireExogenaEnabled?: boolean;
  requireSarlaftEnabled?: boolean;
}) {
  const { isAuthenticated, loading, authScope, user } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <div className="text-6xl mb-4">🚗</div>
          <p className="text-gray-600">Cargando...</p>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    const loginPath = requiredScope === 'saas' ? '/saas/login' : '/login';
    return <Navigate to={loginPath} replace />;
  }

  if (requiredScope && authScope !== requiredScope) {
    return <Navigate to={authScope === 'saas' ? '/saas/backoffice' : '/dashboard'} replace />;
  }

  if (requiredScope === 'tenant' && requiredTenantRoles && requiredTenantRoles.length > 0) {
    const tenantRole = (user as { rol?: TenantRole } | null)?.rol;
    const extras = (user as { modulos_extra?: string[] } | null)?.modulos_extra ?? [];
    const okRole = Boolean(tenantRole && requiredTenantRoles.includes(tenantRole));
    const okExtra = Boolean(extraModulo && extras.includes(extraModulo));
    if (!okRole && !okExtra) {
      return <Navigate to="/dashboard" replace />;
    }
  }

  if (requiredScope === 'tenant' && requireNominaEnabled) {
    const nominaEnabled = Boolean((user as { tenant_nomina_enabled?: boolean } | null)?.tenant_nomina_enabled);
    if (!nominaEnabled) {
      return <Navigate to="/dashboard" replace state={{ nominaLocked: true }} />;
    }
  }

  if (requiredScope === 'tenant' && requireExogenaEnabled) {
    const exogenaEnabled = Boolean((user as { tenant_exogena_enabled?: boolean } | null)?.tenant_exogena_enabled);
    if (!exogenaEnabled) {
      return <Navigate to="/dashboard" replace state={{ exogenaLocked: true }} />;
    }
  }

  if (requiredScope === 'tenant' && requireSarlaftEnabled) {
    const sarlaftEnabled = Boolean((user as { tenant_sarlaft_enabled?: boolean } | null)?.tenant_sarlaft_enabled);
    if (!sarlaftEnabled) {
      return <Navigate to="/dashboard" replace state={{ sarlaftLocked: true }} />;
    }
  }

  return <>{children}</>;
}

function HomeRedirect() {
  const { isAuthenticated, authScope } = useAuth();
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={authScope === 'saas' ? '/saas/backoffice' : '/dashboard'} replace />;
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <AuthProvider>
            <BrandProvider>
              <TenantBillingOverlays />
              <ErrorBoundary>
                <Suspense fallback={<RouteLoadingFallback />}>
                  <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/saas/login" element={<Login />} />
            <Route path="/reset-password" element={<ResetPassword />} />
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute requiredScope="tenant">
                  <Dashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="/recepcion"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'recepcionista', 'inspector']} extraModulo="recepcion">
                  <Recepcion />
                </ProtectedRoute>
              }
            />
            <Route
              path="/caja"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'cajero']} extraModulo="caja">
                  <Caja />
                </ProtectedRoute>
              }
            />
            <Route
              path="/tarifas"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'contador']}>
                  <Tarifas />
                </ProtectedRoute>
              }
            />
            <Route
              path="/proveedores-catalogo"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'contador']}>
                  <ProveedoresCatalogo />
                </ProtectedRoute>
              }
            />
            <Route
              path="/tesoreria"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'contador']}>
                  <Tesoreria />
                </ProtectedRoute>
              }
            />
            <Route
              path="/reportes"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'contador']} extraModulo="reportes">
                  <Reportes />
                </ProtectedRoute>
              }
            />
            <Route path="/usuarios" element={<Navigate to="/organizacion?tab=usuarios" replace />} />
            <Route
              path="/organizacion"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador']}>
                  <Organizacion />
                </ProtectedRoute>
              }
            />
            <Route
              path="/agendamiento"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'recepcionista', 'comercial']} extraModulo="agendamiento">
                  <Agendamiento />
                </ProtectedRoute>
              }
            />
            <Route
              path="/soporte"
              element={
                <ProtectedRoute requiredScope="tenant">
                  <Soporte />
                </ProtectedRoute>
              }
            />
            <Route
              path="/suscripcion"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente']}>
                  <Suscripcion />
                </ProtectedRoute>
              }
            />
            <Route
              path="/documentos"
              element={
                <ProtectedRoute requiredScope="tenant">
                  <Documentos />
                </ProtectedRoute>
              }
            />
            <Route
              path="/sarlaft"
              element={
                <ProtectedRoute
                  requiredScope="tenant"
                  requiredTenantRoles={['gerente', 'administrador', 'oficial_cumplimiento']}
                  requireSarlaftEnabled
                >
                  <Sarlaft />
                </ProtectedRoute>
              }
            />
            <Route
              path="/nomina"
              element={
                <ProtectedRoute
                  requiredScope="tenant"
                  requiredTenantRoles={['gerente', 'administrador']}
                  requireNominaEnabled
                >
                  <Nomina />
                </ProtectedRoute>
              }
            />
            <Route
              path="/contador"
              element={
                <ProtectedRoute
                  requiredScope="tenant"
                  requiredTenantRoles={['gerente', 'administrador', 'contador']}
                  requireExogenaEnabled
                >
                  <Contador />
                </ProtectedRoute>
              }
            />
            <Route
              path="/calidad"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'contador', 'comercial', 'inspector']} extraModulo="calidad">
                  <Calidad />
                </ProtectedRoute>
              }
            />
            <Route
              path="/comunicaciones"
              element={
                <ProtectedRoute requiredScope="tenant" requiredTenantRoles={['gerente', 'administrador', 'comercial']}>
                  <Comunicaciones />
                </ProtectedRoute>
              }
            />
            <Route
              path="/saas/backoffice"
              element={
                <ProtectedRoute requiredScope="saas">
                  <SaaSBackoffice />
                </ProtectedRoute>
              }
            />
                <Route path="/calidad/encuesta/:token" element={<CalidadEncuesta />} />
                <Route path="/agendar/:tenantSlug" element={<AgendarPublico />} />
                <Route
                  path="/sarlaft/verificar/:tenantSlug/:certificateCode"
                  element={<SarlaftVerificarPublico />}
                />
                <Route path="/terminos" element={<LegalDocument docId="terminos" />} />
                <Route path="/politica-de-datos" element={<LegalDocument docId="politica-de-datos" />} />
                <Route path="/aviso-de-privacidad" element={<LegalDocument docId="aviso-de-privacidad" />} />
                <Route path="/:tenantSlug" element={<Login />} />
                <Route path="/" element={<HomeRedirect />} />
                  </Routes>
                </Suspense>
              </ErrorBoundary>
            </BrandProvider>
          </AuthProvider>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

export default App;
