import type { TransitionMatrix } from '@/components/charts/matrix-layout';
import { EMOTION_ORDER } from '@/lib/design/tokens';
import { formatConfidence, formatNumber } from '@/lib/format';
import type {
  ActivityDay,
  Emotion,
  EmotionCount,
  Granularity,
  RiskLevel,
  Spread,
  TrendPoint,
  TurnPoint,
} from '@/types/api';

import { bucketLongLabel } from './range';

/**
 * How the analytics figures are put into words.
 *
 * Every chart carries a text alternative (§8.2), and the KPI cards describe
 * their numbers, so the wording is decided once, here, and unit-tested. The
 * vocabulary is the model's own — levels, emotions, confidence — and never says
 * what a person has or is (§11).
 */

export const RISK_SCALE_NOTE = 'Low 1 · Medium 2 · High 3';

const SCORE_WORDS: Record<1 | 2 | 3, RiskLevel> = { 1: 'Low', 2: 'Medium', 3: 'High' };

/** A mean ordinal risk to two places: "2.14". */
export function formatScore(value: number): string {
  return value.toFixed(2);
}

/**
 * Where a mean sits on the scale, in words: "Medium" when it is within a
 * twentieth of a whole level, otherwise "between Medium and High". A mean is
 * never rounded into a level (ADR-056): 2.4 is not "Medium".
 */
export function scoreWords(value: number): string {
  const nearest = Math.round(value);
  if (Math.abs(value - nearest) <= 0.05 && nearest >= 1 && nearest <= 3) {
    return SCORE_WORDS[nearest as 1 | 2 | 3];
  }
  const low = Math.min(Math.max(Math.floor(value), 1), 2) as 1 | 2;
  return `between ${SCORE_WORDS[low]} and ${SCORE_WORDS[(low + 1) as 2 | 3]}`;
}

/** "± 12%" for a confidence spread, or null when there is none to show. */
export function formatConfidenceSpread(spread: Spread): string | null {
  return spread.sd === null ? null : `± ${formatConfidence(spread.sd)}`;
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`;
}

const GRANULARITY_NOUN: Record<Granularity, string> = { day: 'day', week: 'week', month: 'month' };

/** The bucket with the highest mean risk, earliest first on a tie. */
function peakRisk(trend: readonly TrendPoint[]): TrendPoint | undefined {
  return trend.reduce<TrendPoint | undefined>((best, point) => {
    if (point.risk_mean === null) return best;
    if (!best || best.risk_mean === null || point.risk_mean > best.risk_mean) return point;
    return best;
  }, undefined);
}

export function describeRiskTrend(trend: readonly TrendPoint[], granularity: Granularity): string {
  const filled = trend.filter((p) => p.risk_mean !== null);
  const noun = GRANULARITY_NOUN[granularity];
  if (filled.length === 0) {
    return `Mean risk per ${noun}: no analysed turns in this range.`;
  }
  const peak = peakRisk(trend);
  const averages = trend.filter((p) => p.risk_moving_average !== null);
  const first = averages.at(0)?.risk_moving_average;
  const last = averages.at(-1)?.risk_moving_average;
  const parts = [
    `Mean risk per ${noun}, on a scale of ${RISK_SCALE_NOTE}.`,
    `${filled.length} of ${plural(trend.length, noun)} have analysed turns.`,
  ];
  if (peak?.risk_mean != null) {
    parts.push(
      `The highest is ${formatScore(peak.risk_mean)} (${scoreWords(peak.risk_mean)}), ` +
        `${bucketLongLabel(peak.bucket, granularity)}.`,
    );
  }
  if (first != null && last != null && averages.length > 1) {
    parts.push(
      `The 7-point moving average went from ${formatScore(first)} to ${formatScore(last)}.`,
    );
  }
  return parts.join(' ');
}

export function describeConfidence(trend: readonly TrendPoint[], granularity: Granularity): string {
  const filled = trend.filter((p) => p.confidence.mean !== null);
  const noun = GRANULARITY_NOUN[granularity];
  if (filled.length === 0) {
    return `Mean confidence per ${noun}: no analysed turns in this range.`;
  }
  const means = filled.map((p) => p.confidence.mean as number);
  const low = Math.min(...means);
  const high = Math.max(...means);
  return (
    `The risk model's mean confidence per ${noun}, with a band of one standard ` +
    `deviation either side. It ranged from ${formatConfidence(low)} to ` +
    `${formatConfidence(high)} across ${plural(filled.length, noun)} with analysed turns.`
  );
}

/** Emotions with a count, most frequent first, ties in the palette's order. */
export function rankEmotions(distribution: readonly EmotionCount[]): EmotionCount[] {
  const order = (emotion: Emotion) => EMOTION_ORDER.indexOf(emotion);
  return distribution
    .filter((e) => e.count > 0)
    .sort((a, b) => b.count - a.count || order(a.emotion) - order(b.emotion));
}

export function describeEmotions(distribution: readonly EmotionCount[]): string {
  const ranked = rankEmotions(distribution);
  if (ranked.length === 0) return 'Emotion distribution: no analysed turns in this range.';
  const total = ranked.reduce((a, e) => a + e.count, 0);
  const listed = ranked
    .map((e) => `${e.emotion} ${formatNumber(e.count)} (${formatConfidence(e.share)})`)
    .join(', ');
  return `Primary emotion of ${plural(total, 'analysed turn')}: ${listed}.`;
}

export function describeActivity(days: readonly ActivityDay[]): string {
  const total = days.reduce((a, d) => a + d.turns, 0);
  if (total === 0) {
    return days.length === 1 ? 'No turns on this day.' : `No turns in these ${days.length} days.`;
  }
  const active = days.filter((d) => d.turns > 0);
  const busiest = active.reduce((best, d) => (d.turns > best.turns ? d : best));
  return (
    `${plural(total, 'turn')} on ${plural(active.length, 'day')} of ${days.length}. ` +
    `The busiest day was ${bucketLongLabel(busiest.day, 'day')}, with ${plural(busiest.turns, 'turn')}.`
  );
}

export function describeRiskByTurn(turns: readonly TurnPoint[]): string {
  if (turns.length === 0) return 'Risk by turn: no turn of this conversation has been analysed.';
  const levels = turns.map((t) => `turn ${t.sequence_no} ${t.risk_level}`).join(', ');
  return `Risk level of each analysed turn, in reading order: ${levels}.`;
}

/** One sentence for screen readers and the chart's caption. */
export function describeMatrix(matrix: TransitionMatrix): string {
  if (matrix.total === 0) {
    return 'No transitions: no conversation in this range has two consecutive analysed turns.';
  }
  const steps = (n: number) => (n === 1 ? '1 step' : `${n} steps`);
  const into = matrix.intoHigh
    .filter((i) => i.count > 0)
    .map((i) => `${i.count} from ${i.from}`)
    .join(' and ');
  const intoHigh = matrix.intoHigh.reduce((a, i) => a + i.count, 0);
  return (
    `${steps(matrix.total)} between consecutive analysed turns: ${matrix.up} up, ` +
    `${matrix.down} down, ${matrix.same} level. ` +
    (intoHigh ? `${steps(intoHigh)} rose into High (${into}).` : 'None rose into High.')
  );
}

/** "3 h 20 min", "12 min", "45 s" — a session's length. */
export function formatSeconds(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 48) return rest ? `${hours} h ${rest} min` : `${hours} h`;
  return plural(Math.round(hours / 24), 'day');
}
