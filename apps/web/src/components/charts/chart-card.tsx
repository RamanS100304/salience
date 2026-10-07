'use client';

import { BarChart3, Table2 } from 'lucide-react';
import { useId, useState } from 'react';

import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

/**
 * The frame every chart sits in.
 *
 * It owns what every chart owes its reader, so no chart can forget one of them:
 *
 * - a **title** and, where it helps, a one-line **headline** figure;
 * - a **legend** above the plot whenever there is more than one series;
 * - a **text alternative** (`summary`), shown under the plot for everyone and
 *   tied to it with `aria-describedby` for a screen reader (§8.2);
 * - a **table view** with the same numbers, behind a Chart/Table switch, so no
 *   value is reachable only by hovering (tooltips enhance, they never gate);
 * - an **empty** state inside the same frame, so a range with nothing to show
 *   keeps the page's shape instead of collapsing it.
 *
 * The plot itself is passed in, and is usually loaded lazily: the frame, the
 * summary and the table render with the page, and only the drawing waits.
 */
export interface ChartCardProps {
  title: string;
  /** What is plotted, in a few words. */
  description?: React.ReactNode;
  /** One figure beside the title, e.g. "Mean 1.86". */
  headline?: React.ReactNode;
  legend?: React.ReactNode;
  /** The text alternative. Required: a chart without one is not finished. */
  summary: string;
  table: React.ReactNode;
  /** Shown instead of the plot (and the table) when there is nothing to draw. */
  empty?: React.ReactNode;
  /** The plot's fixed height in pixels, so the card never changes size. */
  plotHeight?: number;
  className?: string;
  children: React.ReactNode;
}

type View = 'chart' | 'table';

export function ChartCard({
  title,
  description,
  headline,
  legend,
  summary,
  table,
  empty,
  plotHeight,
  className,
  children,
}: ChartCardProps) {
  const [view, setView] = useState<View>('chart');
  const summaryId = useId();
  const titleId = useId();

  return (
    <Card className={cn('bg-surface/60 flex flex-col p-5', className)}>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 id={titleId} className="text-sm font-medium">
            {title}
          </h2>
          {description ? (
            <p className="text-muted-foreground text-xs leading-relaxed">{description}</p>
          ) : null}
        </div>
        <div className="flex items-center gap-3">
          {headline ? <div className="text-right text-sm">{headline}</div> : null}
          {empty ? null : (
            <div
              role="group"
              aria-label={`Show ${title} as`}
              className="border-border bg-surface-elevated inline-flex rounded-lg border p-0.5"
            >
              <ViewButton current={view} value="chart" onSelect={setView} icon={BarChart3}>
                Chart
              </ViewButton>
              <ViewButton current={view} value="table" onSelect={setView} icon={Table2}>
                Table
              </ViewButton>
            </div>
          )}
        </div>
      </header>

      {empty ? (
        <div
          className="flex flex-1 items-center justify-center py-8"
          style={{ minHeight: plotHeight }}
        >
          {empty}
        </div>
      ) : view === 'chart' ? (
        <>
          {legend ? <div className="mt-4">{legend}</div> : null}
          <figure
            className="mt-3"
            aria-labelledby={titleId}
            aria-describedby={summaryId}
            style={plotHeight ? { minHeight: plotHeight } : undefined}
          >
            {children}
          </figure>
        </>
      ) : (
        <div className="mt-4 max-h-96 overflow-auto" style={{ minHeight: plotHeight }}>
          {table}
        </div>
      )}

      <p id={summaryId} className="text-muted-foreground mt-3 text-xs leading-relaxed">
        {summary}
      </p>
    </Card>
  );
}

function ViewButton({
  current,
  value,
  onSelect,
  icon: Icon,
  children,
}: {
  current: View;
  value: View;
  onSelect: (view: View) => void;
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
  children: React.ReactNode;
}) {
  const active = current === value;
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={() => onSelect(value)}
      className={cn(
        'focus-visible:ring-ring/40 inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2',
        active
          ? 'bg-background text-foreground shadow-sm'
          : 'text-muted-foreground hover:text-foreground',
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {children}
    </button>
  );
}

export interface ChartTableRow {
  /** Stable identity: a bucket's date, a level, a turn number. */
  key: string;
  cells: readonly React.ReactNode[];
}

/** A plain data table in the charts' style: muted headers, aligned figures. */
export function ChartTable({
  caption,
  columns,
  rows,
}: {
  caption: string;
  columns: readonly { label: string; numeric?: boolean }[];
  rows: readonly ChartTableRow[];
}) {
  return (
    <table className="w-full text-left text-xs">
      <caption className="sr-only">{caption}</caption>
      <thead className="bg-surface-elevated/80 text-muted-foreground sticky top-0 backdrop-blur">
        <tr>
          {columns.map((column) => (
            <th
              key={column.label}
              scope="col"
              className={cn('px-2 py-1.5 font-medium', column.numeric && 'text-right')}
            >
              {column.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-border divide-y">
        {rows.map((row) => (
          <tr key={row.key}>
            {row.cells.map((cell, column) => (
              <td
                key={columns[column]?.label ?? column}
                className={cn('px-2 py-1.5', columns[column]?.numeric && 'text-right tabular-nums')}
              >
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The keys a legend row can show: a line, a dot, a filled band or a bar. */
export function LegendKey({
  color,
  kind,
}: {
  color: string;
  kind: 'line' | 'dot' | 'band' | 'bar';
}) {
  const shape = {
    line: 'h-0.5 w-4 rounded-full',
    dot: 'size-2 rounded-full',
    band: 'h-2.5 w-4 rounded-sm opacity-30',
    bar: 'size-2.5 rounded-sm',
  }[kind];
  return (
    <span
      aria-hidden
      className={cn('inline-block shrink-0', shape)}
      style={{ backgroundColor: color }}
    />
  );
}

export function Legend({
  items,
}: {
  items: readonly { label: string; color: string; kind: 'line' | 'dot' | 'band' | 'bar' }[];
}) {
  return (
    <ul className="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
      {items.map((item) => (
        <li key={item.label} className="inline-flex items-center gap-1.5">
          <LegendKey color={item.color} kind={item.kind} />
          {item.label}
        </li>
      ))}
    </ul>
  );
}
