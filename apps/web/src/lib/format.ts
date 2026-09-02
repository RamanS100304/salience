/**
 * Display formatting.
 *
 * All of it lives here so that a date or a confidence value looks the same in a
 * table, a chart tooltip, and a PDF. Every formatter is locale-aware and
 * timezone-explicit — a research platform that renders timestamps in the
 * server's timezone produces conclusions that are wrong by hours.
 */

const DEFAULT_LOCALE = 'en-GB';

export function formatDateTime(value: string | Date, timeZone?: string): string {
  const date = typeof value === 'string' ? new Date(value) : value;
  return new Intl.DateTimeFormat(DEFAULT_LOCALE, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone,
  }).format(date);
}

export function formatDate(value: string | Date, timeZone?: string): string {
  const date = typeof value === 'string' ? new Date(value) : value;
  return new Intl.DateTimeFormat(DEFAULT_LOCALE, { dateStyle: 'medium', timeZone }).format(date);
}

/** Render a 0–1 model confidence as a percentage. */
export function formatConfidence(value: number, fractionDigits = 0): string {
  return new Intl.NumberFormat(DEFAULT_LOCALE, {
    style: 'percent',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(value);
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat(DEFAULT_LOCALE).format(value);
}

/** Sub-second durations read better in milliseconds than in fractions. */
export function formatDuration(milliseconds: number): string {
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  return `${(milliseconds / 1000).toFixed(2)} s`;
}
