'use client';

import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import { AXIS_TICK, CHART_COLORS, MARKS } from '@/components/charts/theme';
import { useChartMotion } from '@/components/charts/use-chart-motion';
import { formatConfidence, formatNumber } from '@/lib/format';

/**
 * The share of analysed messages rated high risk, per day, week or month.
 *
 * A share rather than a count, so a busy week does not read as a worse one, and
 * a percentage axis from 0 to 100% so the line's height means the same on every
 * page. One series in the accent colour; a period with nothing analysed is a gap
 * in the line, never a drop to zero (ADR-056). The tooltip gives the count behind
 * the percentage, so a reader never mistakes one high-risk message out of two for
 * a crisis.
 */
export interface HighRiskShareDatum {
  key: string;
  label: string;
  longLabel: string;
  /** 0–1, or null when nothing in the period was analysed. */
  share: number | null;
  highRisk: number;
  analysed: number;
}

function Marker(props: { cx?: number; cy?: number; value?: number | null }) {
  const { cx, cy, value } = props;
  if (cx === undefined || cy === undefined || value === null || value === undefined) return null;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={MARKS.markerRadius}
      fill={CHART_COLORS.accent}
      stroke={CHART_COLORS.surface}
      strokeWidth={MARKS.ring}
    />
  );
}

export function HighRiskSharePlot({
  data,
  height,
}: {
  data: readonly HighRiskShareDatum[];
  height: number;
}) {
  const motion = useChartMotion();

  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={[...data]} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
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
              ? (payload?.[0]?.payload as HighRiskShareDatum | undefined)
              : undefined;
            if (!datum) return null;
            return (
              <ChartTooltip
                title={datum.longLabel}
                rows={[
                  {
                    label: 'rated high risk',
                    value: datum.share === null ? '—' : formatConfidence(datum.share),
                    color: CHART_COLORS.accent,
                  },
                ]}
                footer={
                  datum.analysed
                    ? `${formatNumber(datum.highRisk)} of ${formatNumber(datum.analysed)} analysed messages`
                    : 'Nothing analysed'
                }
              />
            );
          }}
        />
        <Line
          type="linear"
          dataKey="share"
          stroke={CHART_COLORS.accent}
          strokeWidth={MARKS.line}
          strokeLinecap="round"
          strokeLinejoin="round"
          dot={<Marker />}
          activeDot={{
            r: MARKS.markerRadius + 1,
            stroke: CHART_COLORS.surface,
            strokeWidth: MARKS.ring,
          }}
          connectNulls={false}
          {...motion}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
