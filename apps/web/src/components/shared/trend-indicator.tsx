import { ArrowDownRight, ArrowRight, ArrowUpRight } from 'lucide-react';

import { cn } from '@/lib/utils';

/**
 * A period-over-period change.
 *
 * The important design decision here is that **direction and meaning are
 * separate props**. In this product a number going up is not automatically
 * good: average risk rising is the worst thing the dashboard can show, while
 * average confidence rising is the best. A component that colours "up" green
 * would therefore be actively misleading on half the KPI cards, which in a
 * clinical-adjacent tool is not a cosmetic problem.
 *
 * The caller states the direction (what the data did) and the intent (what it
 * means). Colour follows intent; the arrow follows direction; the accessible
 * label states both, because colour never carries meaning alone (§8.2).
 */
export type TrendDirection = 'up' | 'down' | 'flat';
export type TrendIntent = 'positive' | 'negative' | 'neutral';

export interface TrendIndicatorProps {
  direction: TrendDirection;
  /** Magnitude of the change, already formatted (e.g. "12%", "3 msgs"). */
  value: string;
  intent?: TrendIntent;
  /** What the change is measured against, e.g. "vs. last week". */
  comparison?: string;
  className?: string;
}

const ICONS = {
  up: ArrowUpRight,
  down: ArrowDownRight,
  flat: ArrowRight,
} as const;

const INTENT_CLASSES: Record<TrendIntent, string> = {
  positive: 'text-risk-low',
  negative: 'text-risk-high',
  neutral: 'text-muted-foreground',
};

const DIRECTION_WORD: Record<TrendDirection, string> = {
  up: 'up',
  down: 'down',
  flat: 'unchanged',
};

export function TrendIndicator({
  direction,
  value,
  intent = 'neutral',
  comparison,
  className,
}: TrendIndicatorProps) {
  const Icon = ICONS[direction];

  return (
    <span className={cn('inline-flex items-center gap-1 text-xs font-medium', className)}>
      <span className={cn('inline-flex items-center gap-1', INTENT_CLASSES[intent])}>
        <Icon className="size-3.5" aria-hidden />
        <span className="sr-only">{DIRECTION_WORD[direction]} </span>
        {value}
      </span>
      {comparison ? <span className="text-muted-foreground">{comparison}</span> : null}
    </span>
  );
}
