import { SkeletonKpiGrid, SkeletonPageHeader } from '@/components/shared/skeletons';
import { Skeleton } from '@/components/ui/skeleton';

/**
 * The loading form of the conversation's analytics page, shaped like the page:
 * the summary, the three length figures, the four headline figures, then chart
 * cards at their real heights, so nothing moves when the figures arrive.
 *
 * Only that page has one. The dashboard, `/analytics` and a subject's
 * analytics deliberately have no `loading.tsx` — see the dashboard page.
 */
export function AnalyticsSkeleton() {
  return (
    <div className="space-y-8">
      <SkeletonPageHeader withActions />
      <Skeleton className="h-28 rounded-xl" />
      <div className="grid gap-4 sm:grid-cols-3">
        <Skeleton className="h-20 rounded-xl" />
        <Skeleton className="h-20 rounded-xl" />
        <Skeleton className="h-20 rounded-xl" />
      </div>
      <SkeletonKpiGrid />
      <div className="grid gap-6 lg:grid-cols-3">
        <Skeleton className="h-[22rem] rounded-xl lg:col-span-2" />
        <Skeleton className="h-[22rem] rounded-xl" />
      </div>
    </div>
  );
}
