'use client';

import Link from 'next/link';

import { ActivityHeatmap } from '@/components/charts/activity-heatmap';
import { ChartCard, ChartTable, Legend } from '@/components/charts/chart-card';
import {
  LazyConfidencePlot,
  LazyEmotionDonutPlot,
  LazyRiskByTurnPlot,
  LazyRiskColumnsPlot,
  LazyRiskTrendPlot,
} from '@/components/charts/lazy-plots';
import { buildMatrix } from '@/components/charts/matrix-layout';
import { RiskDistribution } from '@/components/charts/risk-distribution';
import { RiskTransitionMatrix } from '@/components/charts/risk-transition-matrix';
import { CHART_COLORS, PLOT_HEIGHT, riskColor } from '@/components/charts/theme';
import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import { RISK_ORDER } from '@/lib/design/tokens';
import { formatConfidence, formatNumber } from '@/lib/format';
import type {
  ActivityDay,
  EmotionCount,
  Granularity,
  RiskCount,
  RiskTransition,
  Spread,
  TrendPoint,
  TurnPoint,
} from '@/types/api';

import {
  describeActivity,
  describeConfidence,
  describeEmotions,
  describeMatrix,
  describeRiskByTurn,
  describeRiskTrend,
  formatScore,
  plural,
  rankEmotions,
  scoreWords,
} from '../describe';
import { bucketLongLabel } from '../range';
import {
  levelsPresent,
  toConfidence,
  toEmotionRing,
  toRiskColumns,
  toRiskTrend,
  toTurns,
} from '../shape';

/**
 * Every analytics chart, as a finished card: the plot (loaded lazily), its
 * legend, its text alternative, its table and its empty state. The pages only
 * choose which cards to show and where.
 */

const GRANULARITY_NOUN: Record<Granularity, string> = { day: 'day', week: 'week', month: 'month' };

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-muted-foreground max-w-xs text-center text-sm">{children}</p>;
}

const NOTHING_ANALYSED = 'No analysed turns in this range.';

const dash = (value: number | null, format: (n: number) => string) =>
  value === null ? '—' : format(value);

// ----------------------------------------------------------- risk over time --
export function RiskTrendPanel({
  className,
  trend,
  granularity,
  risk,
}: {
  className?: string;
  trend: readonly TrendPoint[];
  granularity: Granularity;
  risk: Spread;
}) {
  const data = toRiskTrend(trend, granularity);
  const noun = GRANULARITY_NOUN[granularity];
  const averageLabel = '7-point moving average';
  const meanLabel = `Mean of each ${noun}`;
  const hasData = data.some((d) => d.mean !== null);

  return (
    <ChartCard
      className={className}
      title="Risk over time"
      description={`Mean risk level of analysed turns per ${noun} · Low 1, Medium 2, High 3`}
      headline={
        risk.mean === null ? null : (
          <>
            <span className="font-semibold tabular-nums">{formatScore(risk.mean)}</span>
            <span className="text-muted-foreground block text-xs">{scoreWords(risk.mean)}</span>
          </>
        )
      }
      legend={
        <Legend
          items={[
            { label: averageLabel, color: CHART_COLORS.accent, kind: 'line' },
            { label: meanLabel, color: CHART_COLORS.context, kind: 'dot' },
          ]}
        />
      }
      summary={describeRiskTrend(trend, granularity)}
      plotHeight={PLOT_HEIGHT.line}
      empty={hasData ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Mean risk per bucket"
          columns={[
            { label: 'Period' },
            { label: 'Analysed', numeric: true },
            { label: 'High', numeric: true },
            { label: 'Medium', numeric: true },
            { label: 'Low', numeric: true },
            { label: 'Mean', numeric: true },
            { label: 'Moving average', numeric: true },
          ]}
          rows={data.map((d) => ({
            key: d.key,
            cells: [
              d.longLabel,
              formatNumber(d.analysed),
              formatNumber(d.counts.High),
              formatNumber(d.counts.Medium),
              formatNumber(d.counts.Low),
              dash(d.mean, formatScore),
              dash(d.average, formatScore),
            ],
          }))}
        />
      }
    >
      <LazyRiskTrendPlot
        data={data}
        height={PLOT_HEIGHT.line}
        averageLabel={averageLabel}
        meanLabel={meanLabel}
      />
    </ChartCard>
  );
}

// ------------------------------------------------------ levels per bucket --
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
      title="Risk levels per period"
      description={`Analysed turns at each level, per ${GRANULARITY_NOUN[granularity]}`}
      legend={
        <Legend
          items={RISK_ORDER.map((level) => ({
            label: level,
            color: riskColor(level),
            kind: 'bar' as const,
          }))}
        />
      }
      summary={
        present.length
          ? `Stacked counts of analysed turns rated ${RISK_ORDER.join(', ')} in each ${GRANULARITY_NOUN[granularity]}; High is the top segment.`
          : NOTHING_ANALYSED
      }
      plotHeight={PLOT_HEIGHT.line}
      empty={present.length ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Risk levels per bucket"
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

// --------------------------------------------------------------- confidence --
export function ConfidencePanel({
  className,
  trend,
  granularity,
  confidence,
}: {
  className?: string;
  trend: readonly TrendPoint[];
  granularity: Granularity;
  confidence: Spread;
}) {
  const data = toConfidence(trend, granularity);
  const hasData = data.some((d) => d.mean !== null);

  return (
    <ChartCard
      className={className}
      title="Model confidence"
      description={`The risk model's mean confidence per ${GRANULARITY_NOUN[granularity]}, with its spread`}
      headline={
        confidence.mean === null ? null : (
          <>
            <span className="font-semibold tabular-nums">{formatConfidence(confidence.mean)}</span>
            <span className="text-muted-foreground block text-xs">
              {confidence.sd === null ? 'no spread' : `± ${formatConfidence(confidence.sd)}`}
            </span>
          </>
        )
      }
      legend={
        <Legend
          items={[
            { label: 'Mean confidence', color: CHART_COLORS.accent, kind: 'line' },
            { label: '± one standard deviation', color: CHART_COLORS.accent, kind: 'band' },
          ]}
        />
      }
      summary={describeConfidence(trend, granularity)}
      plotHeight={PLOT_HEIGHT.line}
      empty={hasData ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Mean confidence per bucket"
          columns={[
            { label: 'Period' },
            { label: 'Analysed', numeric: true },
            { label: 'Mean', numeric: true },
            { label: 'SD', numeric: true },
          ]}
          rows={data.map((d) => ({
            key: d.key,
            cells: [
              d.longLabel,
              formatNumber(d.analysed),
              dash(d.mean, (n) => formatConfidence(n)),
              dash(d.sd, (n) => formatConfidence(n)),
            ],
          }))}
        />
      }
    >
      <LazyConfidencePlot data={data} height={PLOT_HEIGHT.line} />
    </ChartCard>
  );
}

// ------------------------------------------------------------------ emotion --
export function EmotionPanel({
  className,
  distribution,
}: {
  className?: string;
  distribution: readonly EmotionCount[];
}) {
  const ring = toEmotionRing(distribution);
  const ranked = rankEmotions(distribution);
  const dominant = ranked[0];
  const total = ranked.reduce((a, e) => a + e.count, 0);

  return (
    <ChartCard
      className={className}
      title="Emotion distribution"
      description="The primary emotion of each analysed turn"
      summary={describeEmotions(distribution)}
      plotHeight={PLOT_HEIGHT.donut}
      empty={ring.length ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Emotion distribution"
          columns={[
            { label: 'Emotion' },
            { label: 'Turns', numeric: true },
            { label: 'Share', numeric: true },
          ]}
          rows={distribution.map((e) => ({
            key: e.emotion,
            cells: [e.emotion, formatNumber(e.count), formatConfidence(e.share)],
          }))}
        />
      }
    >
      <div className="grid items-center gap-5 sm:grid-cols-[minmax(0,11rem)_1fr]">
        <LazyEmotionDonutPlot
          data={ring}
          height={PLOT_HEIGHT.donut}
          center={
            dominant ? (
              <>
                <span className="text-muted-foreground text-[11px]">Most frequent</span>
                <span className="text-sm font-semibold">{dominant.emotion}</span>
                <span className="text-muted-foreground text-[11px] tabular-nums">
                  {formatConfidence(dominant.share)}
                </span>
              </>
            ) : null
          }
        />
        <ul className="space-y-1.5" aria-label={`Emotions of ${plural(total, 'analysed turn')}`}>
          {ranked.map((e) => (
            <li
              key={e.emotion}
              className="grid grid-cols-[1fr_auto_3rem] items-center gap-3 text-sm"
            >
              <EmotionChip emotion={e.emotion} size="sm" />
              <span className="tabular-nums">{formatNumber(e.count)}</span>
              <span className="text-muted-foreground text-right text-xs tabular-nums">
                {formatConfidence(e.share)}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </ChartCard>
  );
}

// ---------------------------------------------------------- risk distribution --
export function RiskDistributionPanel({
  className,
  distribution,
  analysed,
}: {
  className?: string;
  distribution: readonly RiskCount[];
  analysed: number;
}) {
  const summary = analysed
    ? `Of ${plural(analysed, 'analysed turn')}: ` +
      distribution
        .map((r) => `${r.level} ${formatNumber(r.count)} (${formatConfidence(r.share)})`)
        .join(', ') +
      '.'
    : NOTHING_ANALYSED;

  return (
    <ChartCard
      className={className}
      title="Risk distribution"
      description="How the analysed turns split across the three levels"
      summary={summary}
      empty={analysed ? undefined : <Empty>{NOTHING_ANALYSED}</Empty>}
      table={
        <ChartTable
          caption="Risk distribution"
          columns={[
            { label: 'Level' },
            { label: 'Turns', numeric: true },
            { label: 'Share', numeric: true },
          ]}
          rows={distribution.map((r) => ({
            key: r.level,
            cells: [r.level, formatNumber(r.count), formatConfidence(r.share)],
          }))}
        />
      }
    >
      <RiskDistribution distribution={distribution} />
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
      title="Activity"
      description="Turns per day, every speaker, in your time zone"
      summary={summary}
      empty={total ? undefined : <Empty>No turns in this range.</Empty>}
      table={
        <>
          <ChartTable
            caption="Turns per day"
            columns={[{ label: 'Day' }, { label: 'Turns', numeric: true }]}
            rows={active.map((d) => ({
              key: d.day,
              cells: [bucketLongLabel(d.day, 'day'), formatNumber(d.turns)],
            }))}
          />
          <p className="text-muted-foreground mt-2 text-xs">
            Days not listed had no turns ({formatNumber(activity.length - active.length)} of{' '}
            {formatNumber(activity.length)}).
          </p>
        </>
      }
    >
      <ActivityHeatmap days={activity} label={summary} />
    </ChartCard>
  );
}

// -------------------------------------------------------------- transitions --
export function TransitionsPanel({
  className,
  transitions,
}: {
  className?: string;
  transitions: readonly RiskTransition[];
}) {
  const matrix = buildMatrix(transitions);
  const summary = describeMatrix(matrix);

  return (
    <ChartCard
      className={className}
      title="Risk transitions"
      description="From one analysed turn to the next, within a conversation"
      headline={
        matrix.total ? (
          <>
            <span className="font-semibold tabular-nums">{formatNumber(matrix.up)}</span>
            <span className="text-muted-foreground block text-xs">
              {matrix.up === 1 ? 'step up' : 'steps up'}
            </span>
          </>
        ) : null
      }
      summary={summary}
      empty={
        matrix.total ? undefined : (
          <Empty>No conversation in this range has two consecutive analysed turns.</Empty>
        )
      }
      table={
        <ChartTable
          caption="Risk transitions"
          columns={[
            { label: 'From' },
            { label: 'To' },
            { label: 'Steps', numeric: true },
            { label: 'Share of row', numeric: true },
          ]}
          rows={matrix.rows.flatMap((row) =>
            row.cells.map((cell) => ({
              key: `${cell.from}-${cell.to}`,
              cells: [
                cell.from,
                cell.to,
                formatNumber(cell.count),
                cell.rowShare === null ? '—' : formatConfidence(cell.rowShare),
              ],
            })),
          )}
        />
      }
    >
      <RiskTransitionMatrix matrix={matrix} />
    </ChartCard>
  );
}

// ------------------------------------------------------------- risk by turn --
export function RiskByTurnPanel({
  className,
  turns,
  workspaceHref,
}: {
  className?: string;
  turns: readonly TurnPoint[];
  workspaceHref: string;
}) {
  const data = toTurns(turns);

  return (
    <ChartCard
      className={className}
      title="Risk by turn"
      description="Each analysed turn's risk level, in reading order · Low 1, Medium 2, High 3"
      summary={describeRiskByTurn(turns)}
      plotHeight={PLOT_HEIGHT.line}
      empty={
        data.length ? undefined : <Empty>No turn of this conversation has been analysed yet.</Empty>
      }
      table={
        <ChartTable
          caption="Risk by turn"
          columns={[
            { label: 'Turn' },
            { label: 'Risk' },
            { label: 'Confidence', numeric: true },
            { label: 'Emotion' },
          ]}
          rows={turns.map((turn) => ({
            key: turn.message_id,
            cells: [
              <Link
                key="turn"
                href={`${workspaceHref}?turn=${turn.sequence_no}`}
                className="text-primary underline-offset-2 hover:underline"
              >
                Turn {turn.sequence_no}
              </Link>,
              <RiskBadge key="risk" level={turn.risk_level} size="sm" bare />,
              formatConfidence(turn.risk_confidence),
              <EmotionChip key="emotion" emotion={turn.primary_emotion} size="sm" />,
            ],
          }))}
        />
      }
    >
      <LazyRiskByTurnPlot data={data} height={PLOT_HEIGHT.line} />
    </ChartCard>
  );
}
