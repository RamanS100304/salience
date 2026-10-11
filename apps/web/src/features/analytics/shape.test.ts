import { describe, expect, it } from 'vitest';

import type { EmotionCount, RiskLevel, SessionAnalyticsRow, TrendPoint } from '@/types/api';

import {
  emotionsPresent,
  levelsPresent,
  toEmotionColumns,
  toHighRiskShare,
  toMessageRisk,
  toRiskColumns,
  peakIsUncertain,
  toTimeline,
} from './shape';

function point(
  bucket: string,
  analysed: number,
  highRisk: number,
  risk: Partial<Record<RiskLevel, number>> = {},
  emotions: Partial<Record<EmotionCount['emotion'], number>> = {},
): TrendPoint {
  return {
    bucket,
    turns: analysed,
    analysed,
    high_risk: highRisk,
    risk_mean: null,
    risk_moving_average: null,
    risk: (['High', 'Medium', 'Low'] as const).map((level) => ({
      level,
      count: risk[level] ?? 0,
      share: 0,
    })),
    confidence: { mean: null, sd: null },
    confidence_moving_average: null,
    emotions: Object.entries(emotions).map(([emotion, count]) => ({
      emotion: emotion as EmotionCount['emotion'],
      count: count ?? 0,
      share: 0,
    })),
  };
}

function row(
  id: string,
  startedAt: string,
  peak: RiskLevel | null,
  unreviewed = 0,
): SessionAnalyticsRow {
  return {
    session_id: id,
    person_id: 'p',
    person_code: 'P1',
    title: id,
    status: 'CLOSED',
    started_at: startedAt,
    last_activity_at: startedAt,
    turns: 4,
    subject_turns: 3,
    analysed: peak ? 3 : 0,
    high_risk: peak === 'High' ? 1 : 0,
    unreviewed_high_risk: unreviewed,
    risk_mean: null,
    peak_risk: peak,
    dominant_emotion: null,
  };
}

describe('risk per period', () => {
  const trend = [point('2026-10-01', 3, 1, { High: 1, Low: 2 }), point('2026-10-02', 0, 0)];

  it('labels a period by its granularity', () => {
    const [first] = toRiskColumns(trend, 'day');
    expect(first?.label).toBe('1 Oct');
    expect(first?.longLabel).toBe('1 Oct 2026');
    expect(toRiskColumns(trend, 'week')[0]?.longLabel).toMatch(/^Week starting/);
  });

  it('gives the stacked columns one field per level', () => {
    expect(toRiskColumns(trend, 'day')[0]).toMatchObject({ High: 1, Medium: 0, Low: 2 });
  });

  it('names only the levels that occur', () => {
    expect(levelsPresent(trend)).toEqual(['High', 'Low']);
  });
});

describe('toHighRiskShare', () => {
  it('is a share of what was analysed, and a gap where nothing was', () => {
    const data = toHighRiskShare([point('2026-10-01', 4, 1), point('2026-10-02', 0, 0)], 'day');
    expect(data.map((d) => d.share)).toEqual([0.25, null]);
    expect(data[0]).toMatchObject({ highRisk: 1, analysed: 4 });
  });
});

describe('emotions per period', () => {
  const trend = [
    point('2026-10-01', 3, 0, {}, { Joy: 1, Despair: 2 }),
    point('2026-10-02', 1, 0, {}, { Hope: 1 }),
  ];

  it('stacks only the emotions that occur, in the palette order', () => {
    expect(emotionsPresent(trend)).toEqual(['Despair', 'Hope', 'Joy']);
  });

  it('gives every period all eight counts, zeros included', () => {
    const [first] = toEmotionColumns(trend, 'day');
    expect(first?.counts.Despair).toBe(2);
    expect(first?.counts.Fear).toBe(0);
    expect(first?.Joy).toBe(1);
  });
});

describe('toMessageRisk', () => {
  it('carries what the tooltip and the table show, and no confidence', () => {
    const [datum] = toMessageRisk([
      {
        message_id: 'm',
        sequence_no: 3,
        sent_at: '2026-10-01T09:00:00Z',
        risk_level: 'High',
        risk_score: 3,
        risk_confidence: 0.9,
        primary_emotion: 'Despair',
        emotion_confidence: 0.5,
      },
    ]);
    expect(datum).toEqual({ sequenceNo: 3, score: 3, level: 'High', emotion: 'Despair' });
  });
});

describe('toTimeline', () => {
  it('lists newest first and compares each conversation with the one before it', () => {
    const entries = toTimeline([
      row('b', '2026-09-10T09:00:00Z', 'High'),
      row('a', '2026-09-01T09:00:00Z', 'Medium'),
      row('c', '2026-09-20T09:00:00Z', 'Low'),
    ]);
    expect(entries.map((e) => [e.row.session_id, e.step])).toEqual([
      ['c', 'lower'],
      ['b', 'higher'],
      ['a', null],
    ]);
  });

  it('makes no comparison with a conversation that was not analysed', () => {
    const entries = toTimeline([
      row('a', '2026-09-01T09:00:00Z', 'High'),
      row('b', '2026-09-10T09:00:00Z', null),
      row('c', '2026-09-20T09:00:00Z', 'High'),
    ]);
    expect(entries.map((e) => e.step)).toEqual([null, null, null]);
  });

  it('calls an equal peak the same', () => {
    const entries = toTimeline([
      row('a', '2026-09-01T09:00:00Z', 'High'),
      row('b', '2026-09-10T09:00:00Z', 'High'),
    ]);
    expect(entries[0]?.step).toBe('same');
  });
});

describe('peakIsUncertain', () => {
  it('is a High peak with no High rating that counts as high risk', () => {
    expect(peakIsUncertain({ peak_risk: 'High', high_risk: 0 })).toBe(true);
    expect(peakIsUncertain({ peak_risk: 'High', high_risk: 1 })).toBe(false);
    expect(peakIsUncertain({ peak_risk: 'Medium', high_risk: 0 })).toBe(false);
    expect(peakIsUncertain({ peak_risk: null, high_risk: 0 })).toBe(false);
  });
});
