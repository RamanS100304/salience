import { ArrowDownRight, ArrowRight, ArrowUpRight } from 'lucide-react';

import { INTENSITY_CLASSES } from '@/components/charts/intensity';
import { type StepDirection, type TransitionMatrix } from '@/components/charts/matrix-layout';
import { RiskBadge } from '@/components/shared/risk-badge';
import { formatConfidence, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';

/**
 * The risk transition matrix (§9) as a table — which is what it is.
 *
 * Rows are the earlier turn, columns the later one. Each cell prints its count
 * and its share of the row, so the numbers never depend on the shading; the
 * shading is one hue, more is stronger, and never a risk colour, because a cell
 * holds a count, not a level. The direction of each step is an arrow as well as
 * a position: up for a rise in level (the early-warning signal §9 names), down
 * for a fall, across for no change.
 */

const ARROWS: Record<StepDirection, { icon: typeof ArrowUpRight; label: string }> = {
  up: { icon: ArrowUpRight, label: 'rise' },
  down: { icon: ArrowDownRight, label: 'fall' },
  same: { icon: ArrowRight, label: 'no change' },
};

export function RiskTransitionMatrix({ matrix }: { matrix: TransitionMatrix }) {
  return (
    <table className="w-full table-fixed border-separate border-spacing-1 text-sm">
      <caption className="text-muted-foreground mb-1 caption-top text-left text-xs">
        Rows: the earlier turn. Columns: the turn after it.
      </caption>
      <thead>
        <tr>
          <th scope="col" className="w-24">
            <span className="sr-only">From</span>
          </th>
          {matrix.rows.map((row) => (
            <th key={row.from} scope="col" className="pb-1 text-center font-normal">
              <span className="sr-only">to </span>
              <RiskBadge level={row.from} size="sm" bare />
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {matrix.rows.map((row) => (
          <tr key={row.from}>
            <th scope="row" className="pr-2 text-left font-normal">
              <span className="sr-only">from </span>
              <RiskBadge level={row.from} size="sm" bare />
            </th>
            {row.cells.map((cell) => {
              const arrow = ARROWS[cell.direction];
              const Arrow = arrow.icon;
              return (
                <td
                  key={cell.to}
                  className={cn(
                    'h-16 rounded-lg px-2 text-center align-middle',
                    INTENSITY_CLASSES[cell.level],
                    cell.level === 0 && 'ring-border ring-1 ring-inset',
                  )}
                >
                  <span className="flex items-center justify-center gap-1">
                    <Arrow className="text-muted-foreground size-3.5" aria-hidden />
                    <span className="sr-only">{arrow.label}, </span>
                    <span className="text-foreground text-base font-semibold tabular-nums">
                      {formatNumber(cell.count)}
                    </span>
                  </span>
                  <span className="text-muted-foreground block text-[11px] tabular-nums">
                    {cell.rowShare === null ? '—' : `${formatConfidence(cell.rowShare)} of row`}
                  </span>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
