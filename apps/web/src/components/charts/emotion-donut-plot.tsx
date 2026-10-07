'use client';

import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import { CHART_COLORS, MARKS, emotionColor } from '@/components/charts/theme';
import { useChartMotion } from '@/components/charts/use-chart-motion';
import { formatConfidence, formatNumber } from '@/lib/format';
import type { Emotion } from '@/types/api';

/**
 * The emotion distribution as a ring: a part-to-whole at a glance.
 *
 * A ring is a poor way to compare two close shares, so it never has to: the
 * labelled list beside it (`EmotionPanel` in the feature) carries every count
 * and share in words, and the ring only gives the shape. Segments are in the
 * palette's fixed order, never sorted by size, so an emotion is always in the
 * same place and keeps its hue from one range to the next. A 2px gap in the
 * surface colour separates neighbours — Fear and Sadness, the pair the palette
 * separates least for a protanope (module record §2), are never told apart by
 * hue alone.
 */
export interface EmotionDatum {
  emotion: Emotion;
  count: number;
  share: number;
}

export function EmotionDonutPlot({
  data,
  height,
  center,
}: {
  data: readonly EmotionDatum[];
  height: number;
  center?: React.ReactNode;
}) {
  const motion = useChartMotion();

  return (
    <div className="relative" style={{ height }}>
      <ResponsiveContainer width="100%" height={height}>
        <PieChart>
          <Pie
            data={[...data]}
            dataKey="count"
            nameKey="emotion"
            innerRadius="62%"
            outerRadius="92%"
            startAngle={90}
            endAngle={-270}
            stroke={CHART_COLORS.surface}
            strokeWidth={MARKS.ring}
            {...motion}
          >
            {data.map((d) => (
              <Cell key={d.emotion} fill={emotionColor(d.emotion)} />
            ))}
          </Pie>
          <Tooltip
            content={({ active, payload }) => {
              const datum = active
                ? (payload?.[0]?.payload as EmotionDatum | undefined)
                : undefined;
              if (!datum) return null;
              return (
                <ChartTooltip
                  title={datum.emotion}
                  rows={[
                    {
                      label: 'of analysed turns',
                      value: formatConfidence(datum.share),
                      color: emotionColor(datum.emotion),
                      key: 'dot',
                    },
                    { label: 'turns', value: formatNumber(datum.count) },
                  ]}
                />
              );
            }}
          />
        </PieChart>
      </ResponsiveContainer>
      {center ? (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          {center}
        </div>
      ) : null}
    </div>
  );
}
