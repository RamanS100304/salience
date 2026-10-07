import { cn } from '@/lib/utils';

/**
 * The readout a chart shows on hover and focus.
 *
 * Values lead and labels follow — the reader already knows the series and
 * wants the number. Each row is keyed by a short stroke or dot of the series
 * colour, never by coloured text. Labels are rendered as React text, so a
 * subject code or a conversation title can never be interpreted as markup.
 *
 * It only ever repeats what the chart's table view and caption already say:
 * a tooltip enhances, it never gates.
 */

export interface TooltipRow {
  label: string;
  value: string;
  /** A CSS colour for the key; omitted for a row that is not a series. */
  color?: string;
  key?: 'line' | 'dot' | 'band';
}

function Key({ color, kind }: { color: string; kind: NonNullable<TooltipRow['key']> }) {
  if (kind === 'dot') {
    return <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: color }} />;
  }
  if (kind === 'band') {
    return (
      <span
        className="h-2.5 w-3 shrink-0 rounded-sm opacity-40"
        style={{ backgroundColor: color }}
      />
    );
  }
  return <span className="h-0.5 w-3 shrink-0 rounded-full" style={{ backgroundColor: color }} />;
}

export function ChartTooltip({
  title,
  rows,
  footer,
  className,
}: {
  title: string;
  rows: readonly TooltipRow[];
  footer?: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'border-border bg-popover text-popover-foreground min-w-40 rounded-lg border px-3 py-2 text-xs shadow-lg',
        className,
      )}
    >
      <p className="text-muted-foreground mb-1.5 font-medium">{title}</p>
      <dl className="space-y-1">
        {rows.map((row) => (
          <div key={row.label} className="flex items-center gap-2">
            {row.color ? <Key color={row.color} kind={row.key ?? 'line'} /> : null}
            <dd className="text-foreground font-semibold tabular-nums">{row.value}</dd>
            <dt className="text-muted-foreground">{row.label}</dt>
          </div>
        ))}
      </dl>
      {footer ? <p className="text-muted-foreground mt-1.5 border-t pt-1.5">{footer}</p> : null}
    </div>
  );
}
