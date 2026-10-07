'use client';

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import { AXIS_TICK, CHART_COLORS, MARKS, riskColor } from '@/components/charts/theme';
import { useChartMotion } from '@/components/charts/use-chart-motion';
import { RISK_ORDER } from '@/lib/design/tokens';
import { formatNumber } from '@/lib/format';
import type { RiskLevel } from '@/types/api';

/**
 * How many analysed turns were rated at each level, per bucket: a stacked
 * column per day, week or month.
 *
 * Low at the base, High on top, in the order every risk legend reads from the
 * top down. Medium always sits between High and Low, so the two hues the
 * palette separates least for a deuteranope never touch (module record §2), and
 * a 2px gap in the surface colour separates every segment. The legend names
 * each level in words, and the tooltip lists all three for the bucket.
 */
export interface RiskColumnDatum {
  key: string;
  label: string;
  longLabel: string;
  counts: Record<RiskLevel, number>;
  High: number;
  Medium: number;
  Low: number;
}

/** Bottom to top. */
const STACK: readonly RiskLevel[] = ['Low', 'Medium', 'High'];

export function RiskColumnsPlot({
  data,
  height,
}: {
  data: readonly RiskColumnDatum[];
  height: number;
}) {
  const motion = useChartMotion();

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={[...data]} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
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
          allowDecimals={false}
          tickFormatter={(value: number) => formatNumber(value)}
          tick={AXIS_TICK}
          tickLine={false}
          axisLine={false}
          width={40}
        />
        <Tooltip
          cursor={{ fill: CHART_COLORS.accentWash }}
          content={({ active, payload }) => {
            const datum = active
              ? (payload?.[0]?.payload as RiskColumnDatum | undefined)
              : undefined;
            if (!datum) return null;
            return (
              <ChartTooltip
                title={datum.longLabel}
                rows={RISK_ORDER.map((level) => ({
                  label: level,
                  value: formatNumber(datum.counts[level]),
                  color: riskColor(level),
                  key: 'dot' as const,
                }))}
              />
            );
          }}
        />
        {STACK.map((level) => (
          <Bar
            key={level}
            dataKey={level}
            name={level}
            stackId="risk"
            fill={riskColor(level)}
            stroke={CHART_COLORS.surface}
            strokeWidth={MARKS.ring}
            maxBarSize={MARKS.maxBarSize}
            radius={level === 'High' ? [4, 4, 0, 0] : 0}
            {...motion}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}
