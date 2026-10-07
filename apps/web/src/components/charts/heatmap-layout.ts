import type { ActivityDay } from '@/types/api';

import { type IntensityLevel, intensity } from './intensity';

/**
 * The activity calendar: one column per week, one row per weekday, Monday
 * first (ISO 8601, as the API's weekly buckets are).
 *
 * The API sends every day of the range, oldest first, with zeros filled in, in
 * the reader's zone. This only arranges them: the first column is padded
 * before the range starts and the last after it ends, and padding is `null`,
 * never a zero — a day outside the range is not a day with no turns.
 */

export interface HeatmapCell {
  day: string;
  turns: number;
  level: IntensityLevel;
  /** 0 = Monday … 6 = Sunday. */
  weekday: number;
}

export interface HeatmapLayout {
  /** Columns of seven, each `null` where the day is outside the range. */
  weeks: (HeatmapCell | null)[][];
  /** The column each month starts in, for the labels above the grid. */
  months: { column: number; label: string }[];
  max: number;
  total: number;
  activeDays: number;
}

export const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as const;

const MONTH = new Intl.DateTimeFormat('en-GB', { month: 'short', timeZone: 'UTC' });

/** An ISO date at UTC midnight, so no zone can move it to another day. */
function isoToUtcDate(iso: string): Date {
  return new Date(`${iso}T00:00:00Z`);
}

/** Monday 0 … Sunday 6. `getUTCDay` counts from Sunday. */
function weekdayOf(iso: string): number {
  return (isoToUtcDate(iso).getUTCDay() + 6) % 7;
}

export function layoutHeatmap(days: readonly ActivityDay[]): HeatmapLayout {
  const max = days.reduce((m, d) => Math.max(m, d.turns), 0);
  const total = days.reduce((sum, d) => sum + d.turns, 0);
  const activeDays = days.filter((d) => d.turns > 0).length;

  const weeks: (HeatmapCell | null)[][] = [];
  const months: { column: number; label: string }[] = [];
  let column: (HeatmapCell | null)[] = [];
  let lastMonth = -1;

  days.forEach((d, index) => {
    const weekday = weekdayOf(d.day);
    if (index === 0) {
      column = Array.from({ length: weekday }, () => null);
    } else if (weekday === 0) {
      weeks.push(column);
      column = [];
    }
    const month = isoToUtcDate(d.day).getUTCMonth();
    if (month !== lastMonth) {
      // A label is drawn over the column a month starts in, unless that would
      // sit on top of the previous label (a month that starts late in a week
      // right after the range's first, partial, month).
      const columnIndex = weeks.length;
      const previous = months.at(-1);
      if (!previous || columnIndex - previous.column >= 2) {
        months.push({ column: columnIndex, label: MONTH.format(isoToUtcDate(d.day)) });
      }
      lastMonth = month;
    }
    column.push({ day: d.day, turns: d.turns, level: intensity(d.turns, max), weekday });
  });

  if (column.length) {
    while (column.length < 7) column.push(null);
    weeks.push(column);
  }

  return { weeks, months, max, total, activeDays };
}
