import { describe, expect, it } from 'vitest';

import type { EmotionCount, TrendPoint } from '@/types/api';

import {
  levelsPresent,
  toConfidence,
  toEmotionRing,
  toRiskColumns,
  toRiskTrend,
  toTurns,
} from './shape';

function point(
  bucket: string,
  confidence: { mean: number | null; sd: number | null },
  risk: { High?: number; Medium?: number; Low?: number } = {},
): TrendPoint {
  return {
    bucket,
    turns: 3,
    analysed: 3,
    high_risk: 0,
    risk_mean: 2,
    risk_moving_average: 2,
    risk: (['High', 'Medium', 'Low'] as const).map((level) => ({
      level,
      count: risk[level] ?? 0,
      share: 0,
    })),
    confidence,
    confidence_moving_average: null,
    emotions: [],
  };
}

describe('toConfidence', () => {
  it('draws a band of one SD, clipped to 0–100%', () => {
    const [low, high] = toConfidence(
      [point('2026-10-01', { mean: 0.1, sd: 0.2 }), point('2026-10-02', { mean: 0.95, sd: 0.1 })],
      'day',
    );
    expect(low?.band?.[0]).toBe(0);
    expect(low?.band?.[1]).toBeCloseTo(0.3);
    expect(high?.band?.[0]).toBeCloseTo(0.85);
    expect(high?.band?.[1]).toBe(1);
  });

  it('draws no band without a spread, and nothing for an empty bucket', () => {
    const [one, none] = toConfidence(
      [point('2026-10-01', { mean: 0.8, sd: null }), point('2026-10-02', { mean: null, sd: null })],
      'day',
    );
    expect(one?.band).toBeNull();
    expect(none).toMatchObject({ mean: null, band: null });
  });
});

describe('risk per bucket', () => {
  const trend = [point('2026-08-31', { mean: null, sd: null }, { High: 2, Low: 1 })];

  it('labels a bucket by its granularity', () => {
    expect(toRiskTrend(trend, 'week')[0]).toMatchObject({
      key: '2026-08-31',
      label: 'w/c 31 Aug',
      longLabel: 'Week starting 31 Aug 2026',
      counts: { High: 2, Medium: 0, Low: 1 },
    });
  });

  it('gives the stacked columns one field per level', () => {
    expect(toRiskColumns(trend, 'week')[0]).toMatchObject({ High: 2, Medium: 0, Low: 1 });
  });

  it('names only the levels that occur', () => {
    expect(levelsPresent(trend)).toEqual(['High', 'Low']);
  });
});

describe('toEmotionRing', () => {
  it('keeps the palette order whatever the counts, and drops zeros', () => {
    const distribution: EmotionCount[] = [
      { emotion: 'Joy', count: 9, share: 0.6 },
      { emotion: 'Despair', count: 1, share: 0.1 },
      { emotion: 'Neutral', count: 0, share: 0 },
      { emotion: 'Hope', count: 5, share: 0.3 },
    ];
    expect(toEmotionRing(distribution).map((d) => d.emotion)).toEqual(['Despair', 'Hope', 'Joy']);
  });
});

describe('toTurns', () => {
  it('carries what the tooltip and the table show', () => {
    expect(
      toTurns([
        {
          message_id: 'm',
          sequence_no: 3,
          sent_at: '2026-10-01T10:00:00Z',
          risk_level: 'High',
          risk_score: 3,
          risk_confidence: 0.8,
          primary_emotion: 'Despair',
          emotion_confidence: 0.7,
        },
      ]),
    ).toEqual([{ sequenceNo: 3, score: 3, level: 'High', confidence: 0.8, emotion: 'Despair' }]);
  });
});
