/**
 * Fechas de la API: el backend guarda instantes en UTC (DateTime naive).
 * Hay que interpretarlos como UTC y mostrarlos en America/Bogota.
 * El VPS no arregla esto: el navegador del CDA sigue viendo el mismo JSON.
 */

const TIMEZONE = 'America/Bogota';
const LOCALE = 'es-CO';

function hasExplicitOffset(raw: string): boolean {
  return /z$/i.test(raw) || /[+-]\d{2}:?\d{2}$/.test(raw);
}

/**
 * Convierte un valor de API a Date.
 * - ISO con Z u offset: se respeta.
 * - Naive con hora (2026-11-27T23:43:00): UTC.
 * - Solo día (2026-11-27): mediodía UTC, mismo día civil en Colombia.
 */
export function parseApiDateTime(value: string | Date | number): Date {
  if (value instanceof Date) return value;
  if (typeof value === 'number') return new Date(value);
  const raw = String(value).trim();
  if (!raw) return new Date(NaN);
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    return new Date(`${raw}T12:00:00.000Z`);
  }
  if (hasExplicitOffset(raw)) {
    return new Date(raw);
  }
  const withT = raw.includes('T') ? raw : raw.replace(' ', 'T');
  return new Date(`${withT}Z`);
}

function ensureUTC(date: string | Date | number): Date {
  return parseApiDateTime(date);
}

/**
 * Formatea una fecha completa con hora
 * @returns "25 de noviembre de 2025, 2:30 p. m."
 */
export function formatDateTime(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(LOCALE, {
    timeZone: TIMEZONE,
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  });
}

/**
 * Formatea una fecha completa con hora (versión corta)
 * @returns "25/11/2025, 2:30 p. m."
 */
export function formatDateTimeShort(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(LOCALE, {
    timeZone: TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  });
}

/**
 * Formatea solo la fecha (sin hora)
 * @returns "25 de noviembre de 2025"
 */
export function formatDate(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString(LOCALE, {
    timeZone: TIMEZONE,
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });
}

/**
 * Formatea solo la fecha (versión corta)
 * @returns "25/11/2025"
 */
export function formatDateShort(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString(LOCALE, {
    timeZone: TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  });
}

/**
 * Formatea solo la hora
 * @returns "2:30 p. m."
 */
export function formatTime(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString(LOCALE, {
    timeZone: TIMEZONE,
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  });
}

/**
 * Formatea solo la hora (formato 24h)
 * @returns "14:30"
 */
export function formatTime24(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString(LOCALE, {
    timeZone: TIMEZONE,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

/**
 * Formatea fecha con día de la semana
 * @returns "lunes, 25 de noviembre de 2025"
 */
export function formatDateWithWeekday(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString(LOCALE, {
    timeZone: TIMEZONE,
    weekday: 'long',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });
}

/**
 * Obtiene la fecha actual en Colombia
 */
export function getNow(): Date {
  return new Date();
}

/**
 * Formatea una fecha para input type="date" (YYYY-MM-DD) en calendario Colombia.
 */
export function formatDateForInput(date: string | Date | number): string {
  const d = ensureUTC(date);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('en-CA', { timeZone: TIMEZONE }).format(d);
}

/** Día calendario actual en Colombia (YYYY-MM-DD), independiente del huso del PC. */
export function colombiaTodayYmd(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: TIMEZONE }).format(new Date());
}

/** Suma días a una fecha civil YYYY-MM-DD (sin usar la zona del navegador). */
export function addCalendarDaysYmd(ymd: string, days: number): string {
  const parts = ymd.split('-').map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return ymd;
  const [y, m, d] = parts;
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  const yy = dt.getUTCFullYear();
  const mm = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const dd = String(dt.getUTCDate()).padStart(2, '0');
  return `${yy}-${mm}-${dd}`;
}

export function firstDayOfMonthYmd(ymd: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return ymd;
  return `${ymd.slice(0, 7)}-01`;
}

export function addCalendarMonthsYmd(ymd: string, months: number): string {
  const parts = ymd.split('-').map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return ymd;
  const [y, m, d] = parts;
  const dt = new Date(Date.UTC(y, m - 1 + months, d));
  const yy = dt.getUTCFullYear();
  const mm = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const dd = String(dt.getUTCDate()).padStart(2, '0');
  return `${yy}-${mm}-${dd}`;
}
