import { describe, expect, it } from 'vitest';

import { layoutHeatmap } from './heatmap-layout';
import { INTENSITY_STEPS, intensity, intensityLegend } from './intensity';

function addDays(iso: string, n: number): string {
  const date = new Date(`${iso}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + n);
  return date.toISOString().slice(0, 10);
}

function days(first: string, turns: number[]) {
  return turns.map((n, i) => ({ day: addDays(first, i), turns: n }));
}

describe('intensity', () => {
  it('is 0 only for nothing, and at least 1 for anything', () => {
    expect(intensity(0, 10)).toBe(0);
    expect(intensity(1, 1000)).toBe(1);
    expect(intensity(1000, 1000)).toBe(INTENSITY_STEPS);
    expect(intensity(5, 0)).toBe(0);
  });

  it('agrees with its own legend for every count up to the maximum', () => {
    for (const max of [1, 2, 3, 7, 10, 13, 100]) {
      const legend = intensityLegend(max);
      for (let count = 1; count <= max; count += 1) {
        const level = intensity(count, max);
        const entry = legend.find((l) => l.level === level);
        expect(entry, `max ${max}, count ${count}`).toBeDefined();
        const [low, high] = entry!.label.split('–').map(Number) as [number, number?];
        expect(count).toBeGreaterThanOrEqual(low);
        expect(count).toBeLessThanOrEqual(high ?? low);
      }
    }
  });

  it('never repeats a level or leaves a gap in the legend', () => {
    expect(intensityLegend(10).map((l) => l.label)).toEqual(['1–2', '3–4', '5–6', '7–8', '9–10']);
    expect(intensityLegend(3).map((l) => l.label)).toEqual(['1', '2', '3']);
    expect(intensityLegend(0)).toEqual([]);
  });
});

describe('layoutHeatmap', () => {
  it('starts each column on a Monday and pads with nulls, not zeros', () => {
    // 1 September 2026 is a Tuesday; 7 September a Monday.
    const layout = layoutHeatmap(days('2026-09-01', [1, 0, 0, 0, 0, 0, 2, 3, 4]));

    expect(layout.weeks).toHaveLength(2);
    expect(layout.weeks[0]?.[0]).toBeNull();
    expect(layout.weeks[0]?.[1]?.day).toBe('2026-09-01');
    expect(layout.weeks[1]?.[0]?.day).toBe('2026-09-07');
    expect(layout.weeks[1]?.[2]?.day).toBe('2026-09-09');
    expect(layout.weeks[1]?.slice(3).every((cell) => cell === null)).toBe(true);
    expect(layout.weeks.every((w) => w.length === 7)).toBe(true);
    expect(layout.weeks[0]?.[2]).toEqual({ day: '2026-09-02', turns: 0, level: 0, weekday: 2 });
  });

  it('counts what it shows', () => {
    const layout = layoutHeatmap(days('2026-09-01', [1, 0, 5, 0]));
    expect(layout).toMatchObject({ max: 5, total: 6, activeDays: 2 });
  });

  it('labels each month over the column it starts in, without overlaps', () => {
    const layout = layoutHeatmap(
      days(
        '2026-08-01',
        Array.from({ length: 92 }, () => 1),
      ),
    );
    expect(layout.months.map((m) => m.label)).toEqual(['Aug', expect.any(String), 'Oct']);
    const columns = layout.months.map((m) => m.column);
    for (let i = 1; i < columns.length; i += 1) {
      expect(columns[i]! - columns[i - 1]!).toBeGreaterThanOrEqual(2);
    }
  });

  it('copes with a range of one day and with none', () => {
    expect(layoutHeatmap(days('2026-09-06', [3])).weeks).toHaveLength(1);
    expect(layoutHeatmap([])).toMatchObject({ weeks: [], max: 0, total: 0 });
  });
});
