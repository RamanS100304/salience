'use client';

import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import { AXIS_TICK, CHART_COLORS, MARKS } from '@/components/charts/theme';
import { useChartMotion } from '@/components/charts/use-chart-motion';
import { formatConfidence } from '@/lib/format';

/**
 * The risk model's mean confidence over time, with its spread (§9: a mean
 * confidence without its spread is misleading).
 *
 * One series and its band: the mean as the line, and one sample standard
 * deviation either side as a 10% wash, clipped to 0–100%. A bucket with one
 * analysed turn has no spread, and draws no band, rather than a band of zero.
 */
export interface ConfidenceDatum {
  key: string;
  label: string;
  longLabel: string;
  mean: number | null;
  sd: number | null;
  band: [number, number] | null;
  analysed: number;
}

export function ConfidencePlot({
  data,
  height,
}: {
  data: readonly ConfidenceDatum[];
  height: number;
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
          domain={[0, 1]}
          ticks={[0, 0.25, 0.5, 0.75, 1]}
          tickFormatter={(value: number) => formatConfidence(value)}
          tick={AXIS_TICK}
          tickLine={false}
          axisLine={false}
          width={48}
        />
        <Tooltip
          cursor={{ stroke: CHART_COLORS.grid, strokeWidth: 1 }}
          content={({ active, payload }) => {
            const datum = active
              ? (payload?.[0]?.payload as ConfidenceDatum | undefined)
              : undefined;
            if (!datum) return null;
            return (
              <ChartTooltip
                title={datum.longLabel}
                rows={[
                  {
                    label: 'Mean confidence',
                    value: datum.mean === null ? '—' : formatConfidence(datum.mean),
                    color: CHART_COLORS.accent,
                  },
                  {
                    label: 'Standard deviation',
                    value: datum.sd === null ? '—' : `± ${formatConfidence(datum.sd)}`,
                    color: CHART_COLORS.accent,
                    key: 'band',
                  },
                ]}
                footer={`${datum.analysed} analysed`}
              />
            );
          }}
        />
        <Area
          type="monotone"
          dataKey="band"
          stroke="none"
          fill={CHART_COLORS.accentWash}
          fillOpacity={1}
          connectNulls={false}
          activeDot={false}
          {...motion}
        />
        <Line
          type="monotone"
          dataKey="mean"
          stroke={CHART_COLORS.accent}
          strokeWidth={MARKS.line}
          strokeLinecap="round"
          strokeLinejoin="round"
          // Every bucket gets a marker: one with empty neighbours would
          // otherwise draw nothing at all, since a line needs two points.
          dot={{
            r: MARKS.markerRadius,
            fill: CHART_COLORS.accent,
            stroke: CHART_COLORS.surface,
            strokeWidth: MARKS.ring,
          }}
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
