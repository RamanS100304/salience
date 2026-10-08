'use client';

import Link from 'next/link';

import { ActivityHeatmap } from '@/components/charts/activity-heatmap';
import { ChartCard, ChartTable, Legend } from '@/components/charts/chart-card';
import {
  LazyEmotionColumnsPlot,
  LazyHighRiskSharePlot,
  LazyRiskByMessagePlot,
  LazyRiskColumnsPlot,
} from '@/components/charts/lazy-plots';
import { CHART_COLORS, PLOT_HEIGHT, emotionColor, riskColor } from '@/components/charts/theme';
import { EmotionChip } from '@/components/shared/emotion-chip';
import { ProgressBar } from '@/components/shared/progress-bar';
import { RiskBadge } from '@/components/shared/risk-badge';
import { Card } from '@/components/ui/card';
import { RISK_ORDER } from '@/lib/design/tokens';
import { formatConfidence, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { ActivityDay, EmotionCount, Granularity, TrendPoint, TurnPoint } from '@/types/api';

import {
  describeActivity,
  describeEmotionTrend,
  describeEmotions,
  describeHighRiskShare,
  describeMessageRisk,
  describeRiskColumns,
  periodNoun,
  plural,
  rankEmotions,
} from '../describe';
import { bucketLongLabel } from '../range';
import {
  emotionsPresent,
  levelsPresent,
  toEmotionColumns,
  toHighRiskShare,
  toMessageRisk,
  toRiskColumns,
} from '../shape';

/**
 * The analytics charts, each a finished card: the plot (loaded lazily), its
 * legend, its text alternative, its table and its empty state (ADR-058). The
 * pages only choose which cards to show and where.
 *
 * Chosen for a clinician reading a caseload (M6 review): counts of messages at
 * each level, the share that was high risk, the emotions, and when people were
 * talking. The research views — mean risk on a 1–3 scale, confidence bands, the
 * transition matrix — are gone from the clinical pages.
 */

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-muted-foreground max-w-xs text-center text-sm">{children}</p>;
}

const NOTHING_ANALYSED = 'No messages were analysed in this range.';

// ------------------------------------------------------ levels per period --
export function RiskColumnsPanel({
  className,
  trend,
  granularity,
}: {
  className?: string;
  trend: readonly TrendPoint[];
  granularity: Granularity;
}) {
  const data = toRiskColumns(trend, granularity);
  const present = levelsPresent(trend);

  return (
    <ChartCard
      className={className}
      title="Risk levels over time"
      description={`Analysed messages at each level, per ${periodNoun(granularity)}`}
      legend={
        <Legend
          items={RISK_ORDER.map((level) => ({
            label: level,
            color: riskColor(level),
            kind: 'bar' as const,
          }))}
        />
      }
      summary={describeRiskColumns(trend, granularity)}
      plotHeight={PLOT_HEIGHT.line}
      empty={present.length ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Risk levels per period"
          columns={[
            { label: 'Period' },
            { label: 'High', numeric: true },
            { label: 'Medium', numeric: true },
            { label: 'Low', numeric: true },
          ]}
          rows={data.map((d) => ({
            key: d.key,
            cells: [d.longLabel, formatNumber(d.High), formatNumber(d.Medium), formatNumber(d.Low)],
          }))}
        />
      }
    >
      <LazyRiskColumnsPlot data={data} height={PLOT_HEIGHT.line} />
    </ChartCard>
  );
}

// --------------------------------------------------------- high-risk share --
export function HighRiskSharePanel({
  className,
  trend,
  granularity,
}: {
  className?: string;
  trend: readonly TrendPoint[];
  granularity: Granularity;
}) {
  const data = toHighRiskShare(trend, granularity);
  const measured = data.filter((d) => d.share !== null);

  return (
    <ChartCard
      className={className}
      title="Share rated high risk"
      description={`Of the messages analysed each ${periodNoun(granularity)}, how many were high risk`}
      legend={
        <Legend
          items={[{ label: 'Share rated high risk', color: CHART_COLORS.accent, kind: 'line' }]}
        />
      }
      summary={describeHighRiskShare(trend, granularity)}
      plotHeight={PLOT_HEIGHT.line}
      empty={measured.length ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Share of messages rated high risk per period"
          columns={[
            { label: 'Period' },
            { label: 'High risk', numeric: true },
            { label: 'Analysed', numeric: true },
            { label: 'Share', numeric: true },
          ]}
          rows={data.map((d) => ({
            key: d.key,
            cells: [
              d.longLabel,
              formatNumber(d.highRisk),
              formatNumber(d.analysed),
              d.share === null ? '—' : formatConfidence(d.share),
            ],
          }))}
        />
      }
    >
      <LazyHighRiskSharePlot data={data} height={PLOT_HEIGHT.line} />
    </ChartCard>
  );
}

// ----------------------------------------------------------- emotions over time --
export function EmotionTrendPanel({
  className,
  trend,
  granularity,
}: {
  className?: string;
  trend: readonly TrendPoint[];
  granularity: Granularity;
}) {
  const data = toEmotionColumns(trend, granularity);
  const present = emotionsPresent(trend);

  return (
    <ChartCard
      className={className}
      title="Emotions over time"
      description={`The main emotion of each analysed message, per ${periodNoun(granularity)}`}
      legend={
        present.length ? (
          <Legend
            items={present.map((emotion) => ({
              label: emotion,
              color: emotionColor(emotion),
              kind: 'bar' as const,
            }))}
          />
        ) : undefined
      }
      summary={describeEmotionTrend(trend, granularity)}
      plotHeight={PLOT_HEIGHT.line}
      empty={present.length ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Emotions per period"
          columns={[{ label: 'Period' }, ...present.map((e) => ({ label: e, numeric: true }))]}
          rows={data.map((d) => ({
            key: d.key,
            cells: [d.longLabel, ...present.map((e) => formatNumber(d.counts[e]))],
          }))}
        />
      }
    >
      <LazyEmotionColumnsPlot data={data} present={present} height={PLOT_HEIGHT.line} />
    </ChartCard>
  );
}

// ----------------------------------------------------------------- activity --
export function ActivityPanel({
  className,
  activity,
}: {
  className?: string;
  activity: readonly ActivityDay[];
}) {
  const total = activity.reduce((a, d) => a + d.turns, 0);
  const summary = describeActivity(activity);
  const active = activity.filter((d) => d.turns > 0);

  return (
    <ChartCard
      className={className}
      title="When people were talking"
      description="Messages per day, from everyone in the conversation, in your time zone"
      summary={summary}
      empty={total ? undefined : <Empty>No messages in this range.</Empty>}
      table={
        <>
          <ChartTable
            caption="Messages per day"
            columns={[{ label: 'Day' }, { label: 'Messages', numeric: true }]}
            rows={active.map((d) => ({
              key: d.day,
              cells: [bucketLongLabel(d.day, 'day'), formatNumber(d.turns)],
            }))}
          />
          <p className="text-muted-foreground mt-2 text-xs">
            Days not listed had no messages ({formatNumber(activity.length - active.length)} of{' '}
            {formatNumber(activity.length)}).
          </p>
        </>
      }
    >
      <ActivityHeatmap days={activity} label={summary} />
    </ChartCard>
  );
}

// ------------------------------------------------------- risk by message --
export function MessageRiskPanel({
  className,
  turns,
  workspaceHref,
}: {
  className?: string;
  turns: readonly TurnPoint[];
  workspaceHref: string;
}) {
  const data = toMessageRisk(turns);

  return (
    <ChartCard
      className={className}
      title="Risk through the conversation"
      description="The level of each of the person's analysed messages, in order"
      summary={describeMessageRisk(turns)}
      plotHeight={PLOT_HEIGHT.line}
      empty={
        data.length ? undefined : (
          <Empty>None of the person&apos;s messages has been analysed yet.</Empty>
        )
      }
      table={
        <ChartTable
          caption="Risk by message"
          columns={[{ label: 'Message' }, { label: 'Risk' }, { label: 'Emotion' }]}
          rows={turns.map((turn) => ({
            key: turn.message_id,
            cells: [
              <Link
                key="message"
                href={`${workspaceHref}?turn=${turn.sequence_no}`}
                className="text-primary underline-offset-2 hover:underline"
              >
                Message {turn.sequence_no}
              </Link>,
              <RiskBadge key="risk" level={turn.risk_level} size="sm" bare />,
              <EmotionChip key="emotion" emotion={turn.primary_emotion} size="sm" />,
            ],
          }))}
        />
      }
    >
      <LazyRiskByMessagePlot data={data} height={PLOT_HEIGHT.line} />
    </ChartCard>
  );
}

// ------------------------------------------------------------ emotion summary --
/**
 * The main emotions, as a short ranked list with a bar each: no chart library,
 * nothing to switch. For one person or one conversation, where the counts are
 * small enough that a list reads faster than a picture.
 */
export function EmotionSummary({
  className,
  distribution,
}: {
  className?: string;
  distribution: readonly EmotionCount[];
}) {
  const ranked = rankEmotions(distribution);
  const total = ranked.reduce((a, e) => a + e.count, 0);
  const top = ranked[0]?.count ?? 0;

  return (
    // Its own height beside a taller chart: stretched, a three-row list sat on
    // top of a card of empty space.
    <Card className={cn('lg:self-start', className)}>
      <div className="space-y-4 p-5">
        <header className="space-y-1">
          <h2 className="text-sm font-medium">Emotions</h2>
          <p className="text-muted-foreground text-xs">The main emotion of each analysed message</p>
        </header>
        {ranked.length ? (
          <ul className="space-y-2.5" aria-label={describeEmotions(distribution)}>
            {ranked.map((e) => (
              <li
                key={e.emotion}
                className="grid grid-cols-[7rem_minmax(0,1fr)_3.5rem] items-center gap-3"
              >
                <EmotionChip emotion={e.emotion} size="sm" className="justify-self-start" />
                <ProgressBar
                  value={e.count}
                  max={top}
                  label={`${e.emotion}: ${plural(e.count, 'message')}`}
                />
                <span className="text-right text-sm tabular-nums">
                  {formatNumber(e.count)}
                  <span className="text-muted-foreground ml-1 text-xs">
                    {total ? formatConfidence(e.count / total) : ''}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground text-sm">{NOTHING_ANALYSED}</p>
        )}
      </div>
    </Card>
  );
}
