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
import type { Emotion, RiskLevel } from '@/types/api';

/**
 * One conversation's risk, message by message, in reading order.
 *
 * The x axis is the message's number, not its time: messages a minute apart and
 * messages a day apart are the same distance in a conversation. Straight
 * segments, never smoothed, because between two analysed messages there is no
 * level to interpolate. Only the person's analysed messages are plotted; the
 * line joins across one that was not (ADR-056). The y axis is the level in words.
 */
export interface MessageRiskDatum {
  sequenceNo: number;
  score: number;
  level: RiskLevel;
  emotion: Emotion;
}

const LEVEL_TICKS: Record<number, string> = { 1: 'Low', 2: 'Medium', 3: 'High' };

export function RiskByMessagePlot({
  data,
  height,
}: {
  data: readonly MessageRiskDatum[];
  height: number;
}) {
  const motion = useChartMotion();

  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={[...data]} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={CHART_COLORS.grid} strokeWidth={1} />
        <XAxis
          dataKey="sequenceNo"
          type="number"
          domain={['dataMin', 'dataMax']}
          allowDecimals={false}
          tickFormatter={(value: number) => `Message ${value}`}
          tick={AXIS_TICK}
          tickLine={false}
          axisLine={{ stroke: CHART_COLORS.grid }}
          minTickGap={24}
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
              ? (payload?.[0]?.payload as MessageRiskDatum | undefined)
              : undefined;
            if (!datum) return null;
            return (
              <ChartTooltip
                title={`Message ${datum.sequenceNo}`}
                rows={[
                  { label: 'risk', value: datum.level, color: CHART_COLORS.accent },
                  { label: 'emotion', value: datum.emotion },
                ]}
              />
            );
          }}
        />
        <Line
          type="linear"
          dataKey="score"
          stroke={CHART_COLORS.accent}
          strokeWidth={MARKS.line}
          strokeLinecap="round"
          strokeLinejoin="round"
          dot={{
            r: MARKS.markerRadius,
            fill: CHART_COLORS.accent,
            stroke: CHART_COLORS.surface,
            strokeWidth: MARKS.ring,
          }}
          activeDot={{ r: 6, stroke: CHART_COLORS.surface, strokeWidth: MARKS.ring }}
          {...motion}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
