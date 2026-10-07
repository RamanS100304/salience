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
import { formatConfidence } from '@/lib/format';
import type { Emotion, RiskLevel } from '@/types/api';

/**
 * One conversation's risk, turn by turn, in reading order.
 *
 * The x axis is the turn's number, not its time: turns a minute apart and turns
 * a day apart are the same distance in a conversation. Straight segments, never
 * smoothed, because between two analysed turns there is no level to
 * interpolate. Only analysed turns are plotted; the line joins across a turn
 * that was not, as the transition matrix does (ADR-056).
 */
export interface TurnDatum {
  sequenceNo: number;
  score: number;
  level: RiskLevel;
  confidence: number;
  emotion: Emotion;
}

const LEVEL_TICKS: Record<number, string> = { 1: 'Low', 2: 'Medium', 3: 'High' };

export function RiskByTurnPlot({ data, height }: { data: readonly TurnDatum[]; height: number }) {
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
          tickFormatter={(value: number) => `Turn ${value}`}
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
            const datum = active ? (payload?.[0]?.payload as TurnDatum | undefined) : undefined;
            if (!datum) return null;
            return (
              <ChartTooltip
                title={`Turn ${datum.sequenceNo}`}
                rows={[
                  { label: 'risk', value: datum.level, color: CHART_COLORS.accent },
                  { label: 'confidence', value: formatConfidence(datum.confidence) },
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
