import type { AnalyticsRange, Granularity } from '@/types/api';

/**
 * The date range an analytics page shows, as it lives in the address bar.
 *
 * `?range=7d|30d|90d|1y` picks a preset; `?from=YYYY-MM-DD&to=YYYY-MM-DD` a
 * custom range, both ends inclusive; `?granularity=day|week|month` overrides
 * the server's choice of buckets. Anything missing or malformed falls back to
 * the default (the last 30 days) rather than failing the page: a hand-edited
 * address should show something, and the API still validates whatever is sent
 * (ADR-055).
 *
 * A preset is turned into dates on the server, in the reader's zone, so that
 * "the last 7 days" ends on the reader's today and the API is always told
 * exactly which days it is asked for.
 */

export const RANGE_PARAM = 'range';
export const FROM_PARAM = 'from';
export const TO_PARAM = 'to';
export const GRANULARITY_PARAM = 'granularity';

export const RANGE_PRESETS = [
  { id: '7d', days: 7, label: '7 days' },
  { id: '30d', days: 30, label: '30 days' },
  { id: '90d', days: 90, label: '90 days' },
  { id: '1y', days: 365, label: '1 year' },
] as const;

export type RangePresetId = (typeof RANGE_PRESETS)[number]['id'];

export const DEFAULT_PRESET: RangePresetId = '30d';

export type RangeSelection =
  { kind: 'preset'; preset: RangePresetId } | { kind: 'custom'; from: string; to: string };

export const GRANULARITIES: readonly Granularity[] = ['day', 'week', 'month'];

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** A real calendar date in `YYYY-MM-DD` form — not merely the right shape. */
export function isIsoDate(value: string | null | undefined): value is string {
  if (!value) return false;
  const match = ISO_DATE.exec(value);
  if (!match) return false;
  const [, y, m, d] = match.map(Number) as [number, number, number, number];
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

function isPreset(value: string | null): value is RangePresetId {
  return RANGE_PRESETS.some((preset) => preset.id === value);
}

/** What the address asks for. A custom range wins over a preset when both are valid. */
export function readRange(params: URLSearchParams): RangeSelection {
  const from = params.get(FROM_PARAM);
  const to = params.get(TO_PARAM);
  if (isIsoDate(from) && isIsoDate(to) && from <= to) {
    return { kind: 'custom', from, to };
  }
  const preset = params.get(RANGE_PARAM);
  return { kind: 'preset', preset: isPreset(preset) ? preset : DEFAULT_PRESET };
}

export function readGranularity(params: URLSearchParams): Granularity | undefined {
  const value = params.get(GRANULARITY_PARAM);
  return GRANULARITIES.find((g) => g === value);
}

/** Calendar arithmetic on ISO dates, in UTC so no zone can move a day. */
export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** Today's date in `timeZone`, as `YYYY-MM-DD`. */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  // en-CA formats a date as YYYY-MM-DD; the parts are read rather than the
  // string, so a future locale change cannot reorder them.
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(now);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
  return `${part('year')}-${part('month')}-${part('day')}`;
}

/** The two dates the API is asked for. */
export function rangeDates(selection: RangeSelection, today: string): { from: string; to: string } {
  if (selection.kind === 'custom') return { from: selection.from, to: selection.to };
  const days = RANGE_PRESETS.find((p) => p.id === selection.preset)?.days ?? 30;
  return { from: addDays(today, -(days - 1)), to: today };
}

/**
 * The address for a new selection, keeping every other parameter.
 *
 * A preset clears `from` and `to`, and a custom range clears `range`, so the
 * address never holds two answers to one question.
 */
export function hrefWith(
  pathname: string,
  current: URLSearchParams,
  change: { range?: RangeSelection; granularity?: Granularity | null },
): string {
  const next = new URLSearchParams(current);
  if (change.range) {
    next.delete(RANGE_PARAM);
    next.delete(FROM_PARAM);
    next.delete(TO_PARAM);
    if (change.range.kind === 'preset') {
      if (change.range.preset !== DEFAULT_PRESET) next.set(RANGE_PARAM, change.range.preset);
    } else {
      next.set(FROM_PARAM, change.range.from);
      next.set(TO_PARAM, change.range.to);
    }
  }
  if (change.granularity !== undefined) {
    if (change.granularity === null) next.delete(GRANULARITY_PARAM);
    else next.set(GRANULARITY_PARAM, change.granularity);
  }
  const query = next.toString();
  return query ? `${pathname}?${query}` : pathname;
}

const DAY_MONTH = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
});
const DAY_MONTH_YEAR = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});
const MONTH_YEAR = new Intl.DateTimeFormat('en-GB', {
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});

/** An ISO date as a Date at UTC midnight, for formatting with `timeZone: 'UTC'`. */
export function isoToUtcDate(iso: string): Date {
  return new Date(`${iso}T00:00:00Z`);
}

/** "8 Oct – 6 Nov 2026 · 30 days" */
export function describeRange(range: AnalyticsRange): string {
  const start = isoToUtcDate(range.start_date);
  const end = isoToUtcDate(range.end_date);
  const sameYear = start.getUTCFullYear() === end.getUTCFullYear();
  const first = sameYear ? DAY_MONTH.format(start) : DAY_MONTH_YEAR.format(start);
  const days = range.days === 1 ? '1 day' : `${range.days} days`;
  return `${first} – ${DAY_MONTH_YEAR.format(end)} · ${days}`;
}

/** How a trend bucket is named on an axis and in a table. */
export function bucketLabel(iso: string, granularity: Granularity): string {
  const date = isoToUtcDate(iso);
  if (granularity === 'month') return MONTH_YEAR.format(date);
  if (granularity === 'week') return `w/c ${DAY_MONTH.format(date)}`;
  return DAY_MONTH.format(date);
}

/** The long form, for tooltips and screen readers. */
export function bucketLongLabel(iso: string, granularity: Granularity): string {
  const date = isoToUtcDate(iso);
  if (granularity === 'month') return MONTH_YEAR.format(date);
  if (granularity === 'week') return `Week starting ${DAY_MONTH_YEAR.format(date)}`;
  return DAY_MONTH_YEAR.format(date);
}

export const GRANULARITY_LABELS: Record<Granularity, string> = {
  day: 'Daily',
  week: 'Weekly',
  month: 'Monthly',
};
