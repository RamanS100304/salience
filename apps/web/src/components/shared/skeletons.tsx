import { KpiCardSkeleton } from '@/components/shared/kpi-card';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/lib/utils';

/**
 * Composed loading placeholders.
 *
 * A skeleton exists to keep the layout still. That only works if it is the
 * shape of the thing it replaces, which is why these are composed here rather
 * than assembled ad hoc in each `loading.tsx` — a hand-built skeleton drifts
 * from its page the first time the page changes, and then it causes the layout
 * shift it was added to prevent.
 */

/** Paragraph placeholder. The last line is short, as real text is. */
export function SkeletonText({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={cn('space-y-2', className)}>
      {Array.from({ length: lines }, (_, index) => (
        <Skeleton key={index} className={cn('h-3.5', index === lines - 1 ? 'w-2/5' : 'w-full')} />
      ))}
    </div>
  );
}

/** The dashboard's KPI row. */
export function SkeletonKpiGrid({ count = 4 }: { count?: number }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: count }, (_, index) => (
        <KpiCardSkeleton key={index} />
      ))}
    </div>
  );
}

/** A generic card grid, for chart panels and list cards. */
export function SkeletonGrid({
  count = 3,
  columns = 3,
  height = 'h-40',
}: {
  count?: number;
  columns?: 2 | 3 | 4;
  height?: string;
}) {
  const columnClass = {
    2: 'sm:grid-cols-2',
    3: 'sm:grid-cols-2 lg:grid-cols-3',
    4: 'sm:grid-cols-2 xl:grid-cols-4',
  }[columns];

  return (
    <div className={cn('grid gap-4', columnClass)}>
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} className={cn('rounded-xl', height)} />
      ))}
    </div>
  );
}

/** A table, including its header row, so the header does not pop in. */
export function SkeletonTable({ rows = 6, columns = 4 }: { rows?: number; columns?: number }) {
  return (
    <div className="border-border overflow-hidden rounded-xl border">
      <div className="border-border bg-surface/60 flex items-center gap-6 border-b px-4 py-3">
        {Array.from({ length: columns }, (_, index) => (
          <Skeleton key={index} className="h-3.5 flex-1" />
        ))}
      </div>
      {Array.from({ length: rows }, (_, rowIndex) => (
        <div
          key={rowIndex}
          className={cn(
            'flex items-center gap-6 px-4 py-4',
            rowIndex > 0 && 'border-border border-t',
          )}
        >
          {Array.from({ length: columns }, (_, columnIndex) => (
            <Skeleton key={columnIndex} className="h-4 flex-1" />
          ))}
        </div>
      ))}
    </div>
  );
}

/** The page heading block, so a title does not jump into place. */
export function SkeletonPageHeader({ withActions = false }: { withActions?: boolean }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="space-y-3">
        <Skeleton className="h-7 w-52" />
        <Skeleton className="h-4 w-80" />
      </div>
      {withActions ? <Skeleton className="h-10 w-32 rounded-lg" /> : null}
    </div>
  );
}
