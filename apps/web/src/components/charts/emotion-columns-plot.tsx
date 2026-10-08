'use client';

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import { AXIS_TICK, CHART_COLORS, MARKS, emotionColor } from '@/components/charts/theme';
import { useChartMotion } from '@/components/charts/use-chart-motion';
import { EMOTION_ORDER } from '@/lib/design/tokens';
import { formatNumber } from '@/lib/format';
import type { Emotion } from '@/types/api';

/**
 * The primary emotion of each analysed message, per day, week or month: a
 * stacked column per period.
 *
 * Only emotions that occur in the range are stacked and named in the legend, in
 * the palette's fixed order, so a colour means the same emotion on every page. A
 * 2px gap in the surface colour separates segments, so two neighbouring hues
 * never merge, and the tooltip names every emotion of the period with its count.
 * Colour is never the only cue (frontend invariant 6): the legend, the tooltip and
 * the table view all name the emotion.
 */
export type EmotionColumnDatum = {
  key: string;
  label: string;
  longLabel: string;
  counts: Record<Emotion, number>;
} & Partial<Record<Emotion, number>>;

export function EmotionColumnsPlot({
  data,
  present,
  height,
}: {
  data: readonly EmotionColumnDatum[];
  /** Emotions that occur in the range, in palette order: the stack, bottom to top. */
  present: readonly Emotion[];
  height: number;
}) {
  const motion = useChartMotion();
  const top = present.at(-1);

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
              ? (payload?.[0]?.payload as EmotionColumnDatum | undefined)
              : undefined;
            if (!datum) return null;
            const rows = EMOTION_ORDER.filter((emotion) => datum.counts[emotion] > 0).map(
              (emotion) => ({
                label: emotion,
                value: formatNumber(datum.counts[emotion]),
                color: emotionColor(emotion),
                key: 'dot' as const,
              }),
            );
            return (
              <ChartTooltip
                title={datum.longLabel}
                rows={rows.length ? rows : [{ label: 'Nothing analysed', value: '—' }]}
              />
            );
          }}
        />
        {present.map((emotion) => (
          <Bar
            key={emotion}
            dataKey={emotion}
            name={emotion}
            stackId="emotion"
            fill={emotionColor(emotion)}
            stroke={CHART_COLORS.surface}
            strokeWidth={MARKS.ring}
            maxBarSize={MARKS.maxBarSize}
            radius={emotion === top ? [4, 4, 0, 0] : 0}
            {...motion}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}
