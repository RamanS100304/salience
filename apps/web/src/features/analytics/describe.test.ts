import { describe, expect, it } from 'vitest';

import { buildMatrix } from '@/components/charts/matrix-layout';
import type { EmotionCount, RiskLevel, RiskTransition, TrendPoint } from '@/types/api';

import {
  describeActivity,
  describeConfidence,
  describeEmotions,
  describeMatrix,
  describeRiskByTurn,
  describeRiskTrend,
  formatConfidenceSpread,
  formatSeconds,
  rankEmotions,
  scoreWords,
} from './describe';

function point(bucket: string, risk: number | null, average: number | null): TrendPoint {
  return {
    bucket,
    turns: risk === null ? 0 : 2,
    analysed: risk === null ? 0 : 2,
    high_risk: 0,
    risk_mean: risk,
    risk_moving_average: average,
    risk: [],
    confidence: { mean: risk === null ? null : 0.8, sd: null },
    confidence_moving_average: null,
    emotions: [],
  };
}

const emotion = (name: EmotionCount['emotion'], count: number, share: number): EmotionCount => ({
  emotion: name,
  count,
  share,
});

describe('scoreWords', () => {
  it('names a whole level only when the mean is at it', () => {
    expect(scoreWords(1)).toBe('Low');
    expect(scoreWords(2.04)).toBe('Medium');
    expect(scoreWords(3)).toBe('High');
  });
  it('never rounds a mean into a level (ADR-056)', () => {
    expect(scoreWords(2.4)).toBe('between Medium and High');
    expect(scoreWords(1.6)).toBe('between Low and Medium');
    expect(scoreWords(2.94)).toBe('between Medium and High');
  });
});

describe('descriptions', () => {
  it('describes a risk trend: coverage, its peak and where the average went', () => {
    const text = describeRiskTrend(
      [point('2026-10-01', 1.5, 1.5), point('2026-10-02', null, 1.5), point('2026-10-03', 2.5, 2)],
      'day',
    );
    expect(text).toBe(
      'Mean risk per day, on a scale of Low 1 · Medium 2 · High 3. 2 of 3 days have analysed ' +
        'turns. The highest is 2.50 (between Medium and High), 3 Oct 2026. The 7-point moving ' +
        'average went from 1.50 to 2.00.',
    );
  });

  it('says so when there is nothing to describe', () => {
    expect(describeRiskTrend([point('2026-10-01', null, null)], 'week')).toBe(
      'Mean risk per week: no analysed turns in this range.',
    );
    expect(describeConfidence([], 'month')).toMatch(/no analysed turns/);
    expect(describeEmotions([emotion('Joy', 0, 0)])).toMatch(/no analysed turns/);
    expect(describeActivity([{ day: '2026-10-01', turns: 0 }])).toBe('No turns on this day.');
    expect(
      describeActivity([
        { day: '2026-10-01', turns: 0 },
        { day: '2026-10-02', turns: 0 },
      ]),
    ).toBe('No turns in these 2 days.');
    expect(describeRiskByTurn([])).toMatch(/no turn/);
  });

  it('ranks emotions by count, ties in the palette order, and drops zeros', () => {
    const ranked = rankEmotions([
      emotion('Hope', 2, 0.4),
      emotion('Despair', 2, 0.4),
      emotion('Joy', 0, 0),
      emotion('Fear', 1, 0.2),
    ]);
    expect(ranked.map((e) => e.emotion)).toEqual(['Despair', 'Hope', 'Fear']);
    expect(describeEmotions(ranked)).toBe(
      'Primary emotion of 5 analysed turns: Despair 2 (40%), Hope 2 (40%), Fear 1 (20%).',
    );
  });

  it('names the busiest day', () => {
    expect(
      describeActivity([
        { day: '2026-10-01', turns: 1 },
        { day: '2026-10-02', turns: 0 },
        { day: '2026-10-03', turns: 4 },
      ]),
    ).toBe('5 turns on 2 days of 3. The busiest day was 3 Oct 2026, with 4 turns.');
  });
});

describe('describeMatrix', () => {
  const levels: RiskLevel[] = ['High', 'Medium', 'Low'];
  const cells = (counts: Record<string, number>): RiskTransition[] =>
    levels.flatMap((from) =>
      levels.map((to) => ({ from_level: from, to_level: to, count: counts[`${from}>${to}`] ?? 0 })),
    );

  it('says how many rose into High, and from where', () => {
    expect(
      describeMatrix(
        buildMatrix(cells({ 'Low>High': 2, 'Medium>High': 1, 'High>High': 3, 'High>Low': 1 })),
      ),
    ).toBe(
      '7 steps between consecutive analysed turns: 3 up, 1 down, 3 level. ' +
        '3 steps rose into High (1 from Medium and 2 from Low).',
    );
  });

  it('says when there is nothing to say', () => {
    expect(describeMatrix(buildMatrix(cells({})))).toMatch(/^No transitions/);
    expect(describeMatrix(buildMatrix(cells({ 'High>High': 1 })))).toMatch(/None rose into High/);
  });
});

describe('formatting', () => {
  it('shows a spread only when there is one', () => {
    expect(formatConfidenceSpread({ mean: 0.8, sd: 0.12 })).toBe('± 12%');
    expect(formatConfidenceSpread({ mean: 0.8, sd: null })).toBeNull();
  });
  it('formats a length', () => {
    expect(formatSeconds(45)).toBe('45 s');
    expect(formatSeconds(1800)).toBe('30 min');
    expect(formatSeconds(3 * 3600 + 20 * 60)).toBe('3 h 20 min');
    expect(formatSeconds(5 * 86400)).toBe('5 days');
  });
});
