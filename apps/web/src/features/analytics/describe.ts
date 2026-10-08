import { EMOTION_ORDER } from '@/lib/design/tokens';
import { formatConfidence, formatNumber } from '@/lib/format';
import type {
  ActivityDay,
  Emotion,
  EmotionCount,
  Granularity,
  RiskDirection,
  RiskTransition,
  TrendPoint,
  TurnPoint,
} from '@/types/api';

import { bucketLongLabel } from './range';

/**
 * How the analytics figures are put into words.
 *
 * Written for a clinician reading a caseload, not for someone studying a model
 * (M6 review): messages and people, levels as words, counts rather than means,
 * and no statistics a reader would need to interpret. Every chart carries a text
 * alternative (§8.2) built here, so the wording is decided once and unit-tested.
 * It describes what the model output and never says what a person has or is
 * (§11).
 */

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`;
}

const GRANULARITY_NOUN: Record<Granularity, string> = { day: 'day', week: 'week', month: 'month' };

export function periodNoun(granularity: Granularity): string {
  return GRANULARITY_NOUN[granularity];
}

/** Steps into High from a lower level between consecutive analysed messages. */
export function escalations(transitions: readonly RiskTransition[]): number {
  return transitions
    .filter((t) => t.to_level === 'High' && t.from_level !== 'High')
    .reduce((sum, t) => sum + t.count, 0);
}

export const DIRECTION_WORDS: Record<RiskDirection, string> = {
  rising: 'Rising',
  steady: 'Steady',
  falling: 'Falling',
};

/** One line under a direction badge: what it was compared with. */
export function directionSentence(direction: RiskDirection | null): string {
  switch (direction) {
    case 'rising':
      return 'Their latest conversation reached a higher level than the one before.';
    case 'falling':
      return 'Their latest conversation stayed at a lower level than the one before.';
    case 'steady':
      return 'Their latest conversation reached the same level as the one before.';
    default:
      return 'Not enough analysed conversations to compare yet.';
  }
}

export function describeRiskColumns(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): string {
  const analysed = trend.reduce((a, p) => a + p.analysed, 0);
  if (analysed === 0) return 'No messages were analysed in this range.';
  const noun = periodNoun(granularity);
  const high = trend.reduce((a, p) => a + (p.risk.find((r) => r.level === 'High')?.count ?? 0), 0);
  // The columns show every High rating; the "High-risk messages" figure counts
  // only those at or above the reader's threshold. Say both, or the two numbers
  // on one page disagree with no explanation.
  const counted = trend.reduce((a, p) => a + p.high_risk, 0);
  const uncertain = high - counted;
  const lead =
    `Messages rated high, medium and low risk in each ${noun}, stacked with high on top. ` +
    `${formatNumber(high)} of the ${formatNumber(analysed)} analysed ${high === 1 ? 'was' : 'were'} rated high`;
  return uncertain > 0
    ? `${lead}; ${formatNumber(counted)} of those ${counted === 1 ? 'counts' : 'count'} as high risk, and ${formatNumber(uncertain)} ${uncertain === 1 ? 'was' : 'were'} uncertain.`
    : `${lead}.`;
}

/** "on 3 Oct 2026", "in the week starting 14 Sept 2026", "in September 2026". */
function periodPhrase(bucket: string, granularity: Granularity): string {
  const label = bucketLongLabel(bucket, granularity);
  if (granularity === 'day') return `on ${label}`;
  return `in ${label.replace(/^Week/, 'the week')}`;
}

/** The period where the share of high-risk messages was greatest, earliest first on a tie. */
function peakShare(trend: readonly TrendPoint[]): TrendPoint | undefined {
  let best: TrendPoint | undefined;
  for (const point of trend) {
    if (!point.analysed) continue;
    if (!best || point.high_risk / point.analysed > best.high_risk / best.analysed) best = point;
  }
  return best;
}

export function describeHighRiskShare(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): string {
  const noun = periodNoun(granularity);
  const measured = trend.filter((p) => p.analysed > 0);
  if (measured.length === 0) return `Share of high-risk messages per ${noun}: nothing analysed.`;
  const peak = peakShare(trend);
  const parts = [
    `The share of analysed messages rated high risk in each ${noun}; ` +
      `${measured.length} of ${plural(trend.length, noun)} had analysed messages.`,
  ];
  if (peak && peak.high_risk > 0) {
    parts.push(
      `It was highest ${periodPhrase(peak.bucket, granularity)}: ` +
        `${formatNumber(peak.high_risk)} of ${formatNumber(peak.analysed)} ` +
        `(${formatConfidence(peak.high_risk / peak.analysed)}).`,
    );
  } else {
    parts.push('No message was rated high risk.');
  }
  return parts.join(' ');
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
  if (ranked.length === 0) return 'No messages were analysed.';
  const total = ranked.reduce((a, e) => a + e.count, 0);
  const listed = ranked.map((e) => `${e.emotion} ${formatNumber(e.count)}`).join(', ');
  return `The main emotion of ${plural(total, 'analysed message')}: ${listed}.`;
}

export function describeEmotionTrend(
  trend: readonly TrendPoint[],
  granularity: Granularity,
): string {
  const totals = new Map<Emotion, number>();
  for (const point of trend) {
    for (const e of point.emotions) totals.set(e.emotion, (totals.get(e.emotion) ?? 0) + e.count);
  }
  const ranked = rankEmotions(
    [...totals].map(([emotion, count]) => ({ emotion, count, share: 0 })),
  );
  if (ranked.length === 0) return 'No messages were analysed in this range.';
  const top = ranked
    .slice(0, 3)
    .map((e) => `${e.emotion} (${formatNumber(e.count)})`)
    .join(', ');
  return `The main emotion of each analysed message, stacked per ${periodNoun(granularity)}. Most common: ${top}.`;
}

export function describeActivity(days: readonly ActivityDay[]): string {
  const total = days.reduce((a, d) => a + d.turns, 0);
  if (total === 0) {
    return days.length === 1
      ? 'No messages on this day.'
      : `No messages in these ${days.length} days.`;
  }
  const active = days.filter((d) => d.turns > 0);
  const busiest = active.reduce((best, d) => (d.turns > best.turns ? d : best));
  return (
    `${plural(total, 'message')} on ${plural(active.length, 'day')} of ${days.length}. ` +
    `The busiest day was ${bucketLongLabel(busiest.day, 'day')}, with ${plural(busiest.turns, 'message')}.`
  );
}

export function describeMessageRisk(turns: readonly TurnPoint[]): string {
  if (turns.length === 0) return 'None of the person’s messages has been analysed yet.';
  const levels = turns.map((t) => `message ${t.sequence_no} ${t.risk_level}`).join(', ');
  return `Risk level of each of the person’s analysed messages, in order: ${levels}.`;
}

/** "3 h 20 min", "12 min", "45 s" — a conversation's length. */
export function formatSeconds(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 48) return rest ? `${hours} h ${rest} min` : `${hours} h`;
  return plural(Math.round(hours / 24), 'day');
}
