import type { EmotionColumnDatum } from '@/components/charts/emotion-columns-plot';
import type { HighRiskShareDatum } from '@/components/charts/high-risk-share-plot';
import type { MessageRiskDatum } from '@/components/charts/risk-by-message-plot';
import type { RiskColumnDatum } from '@/components/charts/risk-columns-plot';
import { EMOTION_ORDER, RISK_ORDER } from '@/lib/design/tokens';
import type {
  Emotion,
  EmotionCount,
  Granularity,
  RiskLevel,
  RiskCount,
  SessionAnalyticsRow,
  TrendPoint,
  TurnPoint,
} from '@/types/api';

import { bucketLabel, bucketLongLabel } from './range';

/**
 * API responses, shaped for the charts and lists.
 *
 * The charts in `components/charts` know nothing of the API; these functions
 * are the only place a `TrendPoint` becomes something a chart draws, so each
 * rule — what an empty period looks like, which emotions are stacked — is
 * decided once and tested here.
 */

function riskCounts(risk: readonly RiskCount[]): Record<RiskLevel, number> {
  const counts = { High: 0, Medium: 0, Low: 0 } satisfies Record<RiskLevel, number>;
  for (const row of risk) counts[row.level] = row.count;
  return counts;
}

function emotionCounts(emotions: readonly EmotionCount[]): Record<Emotion, number> {
  const counts = Object.fromEntries(EMOTION_ORDER.map((e) => [e, 0])) as Record<Emotion, number>;
  for (const row of emotions) counts[row.emotion] = row.count;
  return counts;
}

export function toRiskColumns(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): RiskColumnDatum[] {
  return trend.map((point) => {
    const counts = riskCounts(point.risk);
    return {
      key: point.bucket,
      label: bucketLabel(point.bucket, granularity),
      longLabel: bucketLongLabel(point.bucket, granularity),
      counts,
      ...counts,
    };
  });
}

/**
 * The share of analysed messages that counted as high risk, per period. A period
 * with nothing analysed is null, a gap in the line, not 0%: nothing was measured.
 */
export function toHighRiskShare(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): HighRiskShareDatum[] {
  return trend.map((point) => ({
    key: point.bucket,
    label: bucketLabel(point.bucket, granularity),
    longLabel: bucketLongLabel(point.bucket, granularity),
    share: point.analysed ? point.high_risk / point.analysed : null,
    highRisk: point.high_risk,
    analysed: point.analysed,
  }));
}

/** Emotions that occur anywhere in the trend, in the palette's fixed order. */
export function emotionsPresent(trend: readonly TrendPoint[]): Emotion[] {
  return EMOTION_ORDER.filter((emotion) =>
    trend.some((point) => point.emotions.some((e) => e.emotion === emotion && e.count > 0)),
  );
}

export function toEmotionColumns(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): EmotionColumnDatum[] {
  return trend.map((point) => {
    const counts = emotionCounts(point.emotions);
    return {
      key: point.bucket,
      label: bucketLabel(point.bucket, granularity),
      longLabel: bucketLongLabel(point.bucket, granularity),
      counts,
      ...counts,
    };
  });
}

export function toMessageRisk(turns: readonly TurnPoint[]): MessageRiskDatum[] {
  return turns.map((turn) => ({
    sequenceNo: turn.sequence_no,
    score: turn.risk_score,
    level: turn.risk_level,
    emotion: turn.primary_emotion,
  }));
}

/** Risk levels with a count, High → Low, for a legend that names only what is drawn. */
export function levelsPresent(trend: readonly TrendPoint[]): RiskLevel[] {
  return RISK_ORDER.filter((level) =>
    trend.some((point) => point.risk.some((r) => r.level === level && r.count > 0)),
  );
}

const LEVEL_RANK: Record<RiskLevel, number> = { Low: 1, Medium: 2, High: 3 };

export type ConversationStep = 'higher' | 'same' | 'lower';

export interface TimelineEntry {
  row: SessionAnalyticsRow;
  /** Against the conversation before it in time; null for the first or when either is unrated. */
  step: ConversationStep | null;
}

/**
 * A person's conversations, newest first, each compared with the one before it
 * by the highest level reached — the rule the API's own direction uses
 * (`analytics_service.direction`), so the arrows on the timeline and the badge
 * above it cannot disagree.
 */
export function toTimeline(rows: readonly SessionAnalyticsRow[]): TimelineEntry[] {
  const oldestFirst = [...rows].sort(
    (a, b) => a.started_at.localeCompare(b.started_at) || a.session_id.localeCompare(b.session_id),
  );
  const entries = oldestFirst.map((row, index): TimelineEntry => {
    const before = oldestFirst[index - 1];
    if (!before || !row.peak_risk || !before.peak_risk) return { row, step: null };
    const change = LEVEL_RANK[row.peak_risk] - LEVEL_RANK[before.peak_risk];
    return { row, step: change > 0 ? 'higher' : change < 0 ? 'lower' : 'same' };
  });
  return entries.reverse();
}

/**
 * Whether a conversation's highest rating is a High the model was unsure of.
 *
 * `peak_risk` is the model's highest rating, whatever its certainty, while
 * `high_risk` counts only High ratings at or above the reader's threshold
 * (ADR-056). A conversation can therefore have reached High with no high-risk
 * message in it. Shown as "Reached High · uncertain", so the row does not
 * contradict the flagged list beneath it (M6 review, on Raman's app: Safety
 * follow-up).
 */
export function peakIsUncertain(
  row: Pick<SessionAnalyticsRow, 'peak_risk' | 'high_risk'>,
): boolean {
  return row.peak_risk === 'High' && row.high_risk === 0;
}
