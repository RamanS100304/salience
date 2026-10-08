import { describe, expect, it } from 'vitest';

import type { EmotionCount, RiskLevel, RiskTransition, TrendPoint } from '@/types/api';

import {
  describeActivity,
  describeEmotionTrend,
  describeEmotions,
  describeHighRiskShare,
  describeMessageRisk,
  describeRiskColumns,
  directionSentence,
  escalations,
  formatSeconds,
  rankEmotions,
} from './describe';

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

const emotion = (name: EmotionCount['emotion'], count: number): EmotionCount => ({
  emotion: name,
  count,
  share: 0,
});

function transitions(counts: Partial<Record<`${RiskLevel}>${RiskLevel}`, number>>) {
  const levels: RiskLevel[] = ['High', 'Medium', 'Low'];
  return levels.flatMap((from) =>
    levels.map((to): RiskTransition => ({
      from_level: from,
      to_level: to,
      count: counts[`${from}>${to}`] ?? 0,
    })),
  );
}

describe('escalations', () => {
  it('counts steps into High from a lower level, and nothing else', () => {
    expect(
      escalations(
        transitions({ 'Low>High': 2, 'Medium>High': 1, 'High>High': 5, 'Low>Medium': 3 }),
      ),
    ).toBe(3);
    expect(escalations(transitions({}))).toBe(0);
  });
});

describe('the direction sentence', () => {
  it('says what was compared, and says so when nothing could be', () => {
    expect(directionSentence('rising')).toMatch(/higher level than the one before/);
    expect(directionSentence('falling')).toMatch(/lower level/);
    expect(directionSentence('steady')).toMatch(/same level/);
    expect(directionSentence(null)).toBe('Not enough analysed conversations to compare yet.');
  });
});

describe('descriptions', () => {
  it('describes the levels per period by how many were high', () => {
    expect(
      describeRiskColumns(
        [point('2026-10-01', 3, 1, { High: 1, Low: 2 }), point('2026-10-02', 2, 0, { Low: 2 })],
        'day',
      ),
    ).toBe(
      'Messages rated high, medium and low risk in each day, stacked with high on top. ' +
        '1 of the 5 analysed was rated high.',
    );
    expect(describeRiskColumns([point('2026-10-01', 0, 0)], 'day')).toBe(
      'No messages were analysed in this range.',
    );
  });

  it('says how many High ratings were uncertain, so it agrees with the high-risk figure', () => {
    expect(describeRiskColumns([point('2026-10-01', 4, 1, { High: 3, Low: 1 })], 'day')).toMatch(
      /3 of the 4 analysed were rated high; 1 of those counts as high risk, and 2 were uncertain\.$/,
    );
  });

  it('reads a week as a phrase, not a title', () => {
    expect(describeHighRiskShare([point('2026-09-14', 4, 3)], 'week')).toMatch(
      /It was highest in the week starting /,
    );
  });

  it('names the period with the greatest share of high-risk messages', () => {
    const trend = [point('2026-10-01', 4, 1), point('2026-10-02', 0, 0), point('2026-10-03', 2, 1)];
    expect(describeHighRiskShare(trend, 'day')).toBe(
      'The share of analysed messages rated high risk in each day; 2 of 3 days had analysed ' +
        'messages. It was highest on 3 Oct 2026: 1 of 2 (50%).',
    );
  });

  it('says when no message was high risk, and when nothing was analysed', () => {
    expect(describeHighRiskShare([point('2026-10-01', 3, 0)], 'week')).toMatch(
      /No message was rated high risk\.$/,
    );
    expect(describeHighRiskShare([point('2026-10-01', 0, 0)], 'week')).toBe(
      'Share of high-risk messages per week: nothing analysed.',
    );
  });

  it('ranks emotions by count, ties in the palette order, and drops zeros', () => {
    const ranked = rankEmotions([
      emotion('Joy', 2),
      emotion('Despair', 2),
      emotion('Anger', 0),
      emotion('Fear', 3),
    ]);
    expect(ranked.map((e) => e.emotion)).toEqual(['Fear', 'Despair', 'Joy']);
    expect(describeEmotions([emotion('Fear', 3), emotion('Joy', 1)])).toBe(
      'The main emotion of 4 analysed messages: Fear 3, Joy 1.',
    );
  });

  it('names the three most common emotions over time', () => {
    const trend = [
      point('2026-10-01', 4, 0, {}, { Despair: 2, Joy: 1, Fear: 1 }),
      point('2026-10-08', 3, 0, {}, { Despair: 1, Joy: 1, Hope: 1 }),
    ];
    expect(describeEmotionTrend(trend, 'week')).toBe(
      'The main emotion of each analysed message, stacked per week. ' +
        'Most common: Despair (3), Joy (2), Fear (1).',
    );
  });

  it('names the busiest day, in messages', () => {
    expect(
      describeActivity([
        { day: '2026-10-01', turns: 1 },
        { day: '2026-10-02', turns: 0 },
        { day: '2026-10-03', turns: 4 },
      ]),
    ).toBe('5 messages on 2 days of 3. The busiest day was 3 Oct 2026, with 4 messages.');
    expect(describeActivity([{ day: '2026-10-01', turns: 0 }])).toBe('No messages on this day.');
    expect(
      describeActivity([
        { day: '2026-10-01', turns: 0 },
        { day: '2026-10-02', turns: 0 },
      ]),
    ).toBe('No messages in these 2 days.');
  });

  it('reads a conversation message by message', () => {
    expect(describeMessageRisk([])).toBe('None of the person’s messages has been analysed yet.');
  });
});

describe('formatting', () => {
  it('formats a length', () => {
    expect(formatSeconds(45)).toBe('45 s');
    expect(formatSeconds(20 * 60)).toBe('20 min');
    expect(formatSeconds(3 * 3600 + 20 * 60)).toBe('3 h 20 min');
    expect(formatSeconds(3 * 86400)).toBe('3 days');
  });
});

describe('plain words for a clinician (M6 review)', () => {
  it('never uses the research vocabulary', () => {
    const trend = [point('2026-10-01', 4, 1, { High: 1, Low: 3 }, { Despair: 4 })];
    const texts = [
      describeRiskColumns(trend, 'day'),
      describeHighRiskShare(trend, 'day'),
      describeEmotionTrend(trend, 'day'),
      describeEmotions([emotion('Despair', 4)]),
      describeActivity([{ day: '2026-10-01', turns: 4 }]),
      directionSentence('rising'),
    ].join(' ');
    for (const jargon of ['turn', 'subject', 'confidence', 'mean', 'scale', 'SD', '±']) {
      expect(texts).not.toContain(jargon);
    }
  });
});
