'use client';

import { useMemo, useRef, useState } from 'react';

import { ChartTooltip } from '@/components/charts/chart-tooltip';
import {
  type HeatmapCell,
  WEEKDAY_LABELS,
  layoutHeatmap,
} from '@/components/charts/heatmap-layout';
import { INTENSITY_CLASSES, intensityLegend } from '@/components/charts/intensity';
import { formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { ActivityDay } from '@/types/api';

/**
 * Turns per day, as a calendar (architecture §9: messages per day).
 *
 * A grid of weeks by weekdays in one hue, more is stronger (`intensity.ts`).
 * Drawn by hand: it is a labelled grid, not a plot, and needs nothing a chart
 * library offers.
 *
 * The grid is one image to assistive technology, described by the card's
 * summary; a day-by-day reading is the card's table view. That keeps a year of
 * days from being 365 tab stops. On a pointer, one readout follows the cell
 * under it.
 */

const DAY = new Intl.DateTimeFormat('en-GB', {
  weekday: 'short',
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});

const dayLabel = (iso: string) => DAY.format(new Date(`${iso}T00:00:00Z`));

export function ActivityHeatmap({ days, label }: { days: readonly ActivityDay[]; label: string }) {
  const layout = useMemo(() => layoutHeatmap(days), [days]);
  const legend = intensityLegend(layout.max);
  const frame = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<{
    cell: HeatmapCell;
    x: number;
    y: number;
    bottom: number;
    width: number;
  } | null>(null);

  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-day]');
    const box = frame.current?.getBoundingClientRect();
    if (!target || !box) {
      setHover(null);
      return;
    }
    const week = Number(target.dataset.week);
    const weekday = Number(target.dataset.weekday);
    const cell = layout.weeks[week]?.[weekday];
    if (!cell) {
      setHover(null);
      return;
    }
    const rect = target.getBoundingClientRect();
    setHover({
      cell,
      x: rect.left - box.left + rect.width / 2,
      y: rect.top - box.top,
      bottom: rect.bottom - box.top,
      width: box.width,
    });
  };

  return (
    <div className="space-y-3">
      {/* The readout is a sibling of the scrolling frame, not inside it: a box
          with overflow-x: auto clips on both axes, and inside it the readout
          for the top rows was cut off above the grid (found on Raman's machine
          in the M6 review). */}
      <div className="relative">
        <div
          ref={frame}
          className="overflow-x-auto pb-1"
          onPointerMove={onPointerMove}
          onPointerLeave={() => setHover(null)}
        >
          <div role="img" aria-label={label} className="inline-flex min-w-full gap-2">
            <div
              aria-hidden
              className="text-muted-foreground grid grid-rows-[1rem_repeat(7,0.875rem)] gap-0.5 pt-px text-[10px] leading-[0.875rem]"
            >
              <span />
              {WEEKDAY_LABELS.map((weekday, index) => (
                <span key={weekday} className={cn(index % 2 === 1 && 'invisible')}>
                  {weekday}
                </span>
              ))}
            </div>
            <div aria-hidden className="relative">
              <div className="text-muted-foreground relative h-4 text-[10px]">
                {layout.months.map((month) => (
                  <span
                    key={`${month.column}-${month.label}`}
                    className="absolute top-0"
                    style={{ left: `calc(${month.column} * 1rem)` }}
                  >
                    {month.label}
                  </span>
                ))}
              </div>
              <div className="flex gap-0.5">
                {layout.weeks.map((week, weekIndex) => (
                  <div
                    key={week.find(Boolean)?.day ?? weekIndex}
                    className="grid grid-rows-7 gap-0.5"
                  >
                    {week.map((cell, weekday) =>
                      cell ? (
                        <span
                          key={cell.day}
                          data-day={cell.day}
                          data-week={weekIndex}
                          data-weekday={weekday}
                          className={cn(
                            'size-3.5 rounded-[3px] transition-[outline] duration-150',
                            INTENSITY_CLASSES[cell.level],
                            cell.level === 0 && 'ring-border ring-1 ring-inset',
                            hover?.cell.day === cell.day && 'outline-foreground outline outline-1',
                          )}
                        />
                      ) : (
                        <span key={`pad-${weekday}`} className="size-3.5" />
                      ),
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {hover ? <Readout hover={hover} /> : null}
      </div>

      {legend.length ? (
        <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden
              className={cn(
                'ring-border size-3 rounded-[3px] ring-1 ring-inset',
                INTENSITY_CLASSES[0],
              )}
            />
            none
          </span>
          {legend.map((entry) => (
            <span key={entry.level} className="inline-flex items-center gap-1.5">
              <span
                aria-hidden
                className={cn('size-3 rounded-[3px]', INTENSITY_CLASSES[entry.level])}
              />
              {entry.label}
            </span>
          ))}
          <span>messages a day</span>
        </div>
      ) : null}
    </div>
  );
}

/** How tall the readout is, near enough: above the cell when it fits, else below. */
const READOUT_HEIGHT = 64;
/** Half its width, near enough: keep it inside the card at either edge. */
const READOUT_HALF_WIDTH = 80;

function Readout({
  hover,
}: {
  hover: { cell: HeatmapCell; x: number; y: number; bottom: number; width: number };
}) {
  const below = hover.y < READOUT_HEIGHT;
  const align =
    hover.x < READOUT_HALF_WIDTH
      ? 'left'
      : hover.x > hover.width - READOUT_HALF_WIDTH
        ? 'right'
        : 'center';
  return (
    <div
      className={cn(
        'pointer-events-none absolute z-10',
        below ? 'translate-y-0' : '-translate-y-full',
        align === 'center' && '-translate-x-1/2',
        align === 'right' && '-translate-x-full',
      )}
      style={{
        left:
          align === 'left' ? Math.max(hover.x - 12, 0) : align === 'right' ? hover.x + 12 : hover.x,
        top: below ? hover.bottom + 6 : hover.y - 6,
      }}
    >
      <ChartTooltip
        title={dayLabel(hover.cell.day)}
        rows={[
          {
            label: hover.cell.turns === 1 ? 'message' : 'messages',
            value: formatNumber(hover.cell.turns),
          },
        ]}
      />
    </div>
  );
}
