/**
 * Debe coincidir con backend/app/core/modulos_extra.py.
 * El rol abre lo suyo. Aquí solo lo que se puede sumar, y solo si el rol no lo trae.
 */
export const MODULOS_EXTRA = ['recepcion', 'caja', 'agendamiento', 'calidad', 'reportes'] as const;

export type ModuloExtra = (typeof MODULOS_EXTRA)[number];

const ROLES_DEL_MODULO: Record<ModuloExtra, readonly string[]> = {
  recepcion: ['gerente', 'administrador', 'recepcionista', 'inspector'],
  caja: ['gerente', 'administrador', 'cajero'],
  agendamiento: ['gerente', 'administrador', 'recepcionista', 'comercial'],
  calidad: ['gerente', 'administrador', 'contador', 'comercial', 'inspector'],
  reportes: ['gerente', 'administrador', 'contador'],
};

export const ETIQUETA_MODULO: Record<ModuloExtra, string> = {
  recepcion: 'Recepción',
  caja: 'Caja',
  agendamiento: 'Agendamiento',
  calidad: 'Calidad',
  reportes: 'Reportes',
};

export function esModuloExtra(value: string): value is ModuloExtra {
  return (MODULOS_EXTRA as readonly string[]).includes(value);
}

export function rolTieneModulo(rol: string | undefined, modulo: ModuloExtra): boolean {
  return ROLES_DEL_MODULO[modulo].includes(rol || '');
}

export function entraModulo(
  rol: string | undefined,
  extras: readonly string[] | undefined,
  modulo: ModuloExtra,
): boolean {
  if (rolTieneModulo(rol, modulo)) return true;
  return (extras || []).includes(modulo);
}

export function modulosQueFaltan(rol: string | undefined): ModuloExtra[] {
  return MODULOS_EXTRA.filter((modulo) => !rolTieneModulo(rol, modulo));
}

export function etiquetaModulos(extras: readonly string[] | undefined): string {
  return (extras || [])
    .filter(esModuloExtra)
    .map((modulo) => ETIQUETA_MODULO[modulo])
    .join(', ');
}

export function cajaExtraPideSede(rol: string | undefined, extras: readonly string[]): boolean {
  return extras.includes('caja') && (rol === 'contador' || rol === 'oficial_cumplimiento');
}
