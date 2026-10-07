import type { ConfidenceDatum } from '@/components/charts/confidence-plot';
import type { EmotionDatum } from '@/components/charts/emotion-donut-plot';
import type { RiskColumnDatum } from '@/components/charts/risk-columns-plot';
import type { TurnDatum } from '@/components/charts/risk-by-turn-plot';
import type { RiskTrendDatum } from '@/components/charts/risk-trend-plot';
import { EMOTION_ORDER, RISK_ORDER } from '@/lib/design/tokens';
import type {
  EmotionCount,
  Granularity,
  RiskCount,
  RiskLevel,
  TrendPoint,
  TurnPoint,
} from '@/types/api';

import { bucketLabel, bucketLongLabel } from './range';

/**
 * API responses, shaped for the charts.
 *
 * The charts in `components/charts` know nothing of the API; these functions
 * are the only place a `TrendPoint` becomes something a chart draws, so each
 * rule — what an empty bucket looks like, how a band is clipped — is decided
 * once and tested here.
 */

function riskCounts(risk: readonly RiskCount[]): Record<RiskLevel, number> {
  const counts = { High: 0, Medium: 0, Low: 0 } satisfies Record<RiskLevel, number>;
  for (const row of risk) counts[row.level] = row.count;
  return counts;
}

export function toRiskTrend(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): RiskTrendDatum[] {
  return trend.map((point) => ({
    key: point.bucket,
    label: bucketLabel(point.bucket, granularity),
    longLabel: bucketLongLabel(point.bucket, granularity),
    mean: point.risk_mean,
    average: point.risk_moving_average,
    analysed: point.analysed,
    counts: riskCounts(point.risk),
  }));
}

/** The band is one SD either side of the mean, clipped to 0–1; none without an SD. */
export function toConfidence(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): ConfidenceDatum[] {
  return trend.map((point) => {
    const { mean, sd } = point.confidence;
    return {
      key: point.bucket,
      label: bucketLabel(point.bucket, granularity),
      longLabel: bucketLongLabel(point.bucket, granularity),
      mean,
      sd,
      band: mean === null || sd === null ? null : [Math.max(0, mean - sd), Math.min(1, mean + sd)],
      analysed: point.analysed,
    };
  });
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

/** Emotions with a count, in the palette's fixed order: the ring's segments. */
export function toEmotionRing(distribution: readonly EmotionCount[]): EmotionDatum[] {
  const byEmotion = new Map(distribution.map((e) => [e.emotion, e]));
  return EMOTION_ORDER.flatMap((emotion) => {
    const row = byEmotion.get(emotion);
    return row && row.count > 0 ? [{ emotion, count: row.count, share: row.share }] : [];
  });
}

export function toTurns(turns: readonly TurnPoint[]): TurnDatum[] {
  return turns.map((turn) => ({
    sequenceNo: turn.sequence_no,
    score: turn.risk_score,
    level: turn.risk_level,
    confidence: turn.risk_confidence,
    emotion: turn.primary_emotion,
  }));
}

/** Risk levels with a count, High → Low, for a legend that names only what is drawn. */
export function levelsPresent(trend: readonly TrendPoint[]): RiskLevel[] {
  return RISK_ORDER.filter((level) =>
    trend.some((point) => point.risk.some((r) => r.level === level && r.count > 0)),
  );
}
