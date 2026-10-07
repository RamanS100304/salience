'use client';

import {
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import { AXIS_TICK, CHART_COLORS, MARKS, riskColor } from '@/components/charts/theme';
import { useChartMotion } from '@/components/charts/use-chart-motion';
import { RISK_ORDER } from '@/lib/design/tokens';
import type { RiskLevel } from '@/types/api';

/**
 * Mean ordinal risk over time (architecture §9): the trailing moving average as
 * the line the chart is about, and each bucket's own mean as a quiet dot beneath
 * it.
 *
 * One axis, ordinal: Low 1, Medium 2, High 3, labelled with the words. The risk
 * hues are not used for the marks — the position on that axis is the level, and
 * colouring a line by level would make a colour-blind reader depend on a hue
 * pair the palette cannot separate for them (module record §2). They appear only
 * in the tooltip's counts, each beside its word.
 */
export interface RiskTrendDatum {
  key: string;
  label: string;
  longLabel: string;
  mean: number | null;
  average: number | null;
  analysed: number;
  counts: Record<RiskLevel, number>;
}

const LEVEL_TICKS: Record<number, string> = { 1: 'Low', 2: 'Medium', 3: 'High' };

function Marker(props: { cx?: number; cy?: number }) {
  const { cx, cy } = props;
  if (cx === undefined || cy === undefined) return null;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={MARKS.markerRadius}
      fill={CHART_COLORS.context}
      stroke={CHART_COLORS.surface}
      strokeWidth={MARKS.ring}
    />
  );
}

export function RiskTrendPlot({
  data,
  height,
  averageLabel,
  meanLabel,
}: {
  data: readonly RiskTrendDatum[];
  height: number;
  averageLabel: string;
  meanLabel: string;
}) {
  const motion = useChartMotion();

  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={[...data]} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} strokeWidth={1} />
        <XAxis
          dataKey="label"
          tick={AXIS_TICK}
          tickLine={false}
          axisLine={{ stroke: CHART_COLORS.grid }}
          minTickGap={24}
          interval="preserveStartEnd"
        />
        <YAxis
          domain={[1, 3]}
          ticks={[1, 2, 3]}
          tickFormatter={(value: number) => LEVEL_TICKS[value] ?? ''}
          tick={AXIS_TICK}
          tickLine={false}
          axisLine={false}
          width={64}
        />
        <Tooltip
          cursor={{ stroke: CHART_COLORS.grid, strokeWidth: 1 }}
          content={({ active, payload }) => {
            const datum = active
              ? (payload?.[0]?.payload as RiskTrendDatum | undefined)
              : undefined;
            if (!datum) return null;
            return (
              <ChartTooltip
                title={datum.longLabel}
                rows={[
                  {
                    label: averageLabel,
                    value: datum.average === null ? '—' : datum.average.toFixed(2),
                    color: CHART_COLORS.accent,
                  },
                  {
                    label: meanLabel,
                    value: datum.mean === null ? '—' : datum.mean.toFixed(2),
                    color: CHART_COLORS.context,
                    key: 'dot',
                  },
                  ...RISK_ORDER.map((level) => ({
                    label: level,
                    value: String(datum.counts[level]),
                    color: riskColor(level),
                    key: 'dot' as const,
                  })),
                ]}
                footer={`${datum.analysed} analysed`}
              />
            );
          }}
        />
        <Scatter dataKey="mean" shape={<Marker />} {...motion} />
        <Line
          type="monotone"
          dataKey="average"
          stroke={CHART_COLORS.accent}
          strokeWidth={MARKS.line}
          strokeLinecap="round"
          strokeLinejoin="round"
          dot={false}
          activeDot={{
            r: MARKS.markerRadius,
            stroke: CHART_COLORS.surface,
            strokeWidth: MARKS.ring,
          }}
          connectNulls={false}
          {...motion}
        />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
