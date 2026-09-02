import type { LucideIcon } from 'lucide-react';

import { AnimatedNumber } from '@/components/motion/animated-number';
import { TrendIndicator, type TrendIndicatorProps } from '@/components/shared/trend-indicator';
import { Card } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { formatConfidence, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';

/**
 * A single headline metric.
 *
 * The dashboard is a grid of these, so the component owns the whole visual
 * contract — label placement, numeral size, icon treatment, trend position —
 * and a page composing them cannot make two cards disagree.
 *
 * `value` accepts a number *or* a node. The numeric form animates and formats
 * consistently; the node form is the escape hatch for a metric whose headline
 * is not a number, such as a dominant emotion label.
 */
export interface KpiCardProps {
  label: string;
  value: number | React.ReactNode;
  /** How a numeric value is rendered. Ignored when `value` is a node. */
  format?: 'number' | 'percent';
  /** Fractional digits for the percent format. */
  precision?: number;
  icon?: LucideIcon;
  /** One short line under the number, e.g. "across 12 sessions". */
  description?: React.ReactNode;
  trend?: TrendIndicatorProps;
  /** Accent the icon with a semantic colour, e.g. `text-risk-high`. */
  accentClassName?: string;
  className?: string;
}

export function KpiCard({
  label,
  value,
  format = 'number',
  precision = 0,
  icon: Icon,
  description,
  trend,
  accentClassName,
  className,
}: KpiCardProps) {
  const formatter =
    format === 'percent'
      ? (n: number) => formatConfidence(n, precision)
      : (n: number) => formatNumber(Math.round(n));

  return (
    <Card className={cn('bg-surface/60 p-5', className)}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-muted-foreground text-sm font-medium">{label}</p>
        {Icon ? (
          <span
            className={cn(
              'border-border bg-surface-elevated flex size-8 shrink-0 items-center justify-center rounded-lg border',
              accentClassName ?? 'text-muted-foreground',
            )}
          >
            <Icon className="size-4" aria-hidden />
          </span>
        ) : null}
      </div>

      <div className="mt-4 flex items-baseline gap-3">
        <span className="text-3xl font-semibold tabular-nums tracking-tight">
          {typeof value === 'number' ? <AnimatedNumber value={value} format={formatter} /> : value}
        </span>
        {trend ? <TrendIndicator {...trend} /> : null}
      </div>

      {description ? (
        <p className="text-muted-foreground mt-2 text-xs leading-relaxed">{description}</p>
      ) : null}
    </Card>
  );
}

/** The loading form of a KPI card, shaped so the grid does not reflow. */
export function KpiCardSkeleton() {
  return (
    <Card className="bg-surface/60 p-5">
      <div className="flex items-start justify-between gap-3">
        <Skeleton className="h-4 w-28" />
        <Skeleton className="size-8 rounded-lg" />
      </div>
      <Skeleton className="mt-5 h-8 w-20" />
      <Skeleton className="mt-3 h-3 w-36" />
    </Card>
  );
}
