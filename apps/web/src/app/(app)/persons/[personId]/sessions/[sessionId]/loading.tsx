import { SkeletonPageHeader, SkeletonText } from '@/components/shared/skeletons';
import { Skeleton } from '@/components/ui/skeleton';

/**
 * Shaped like the conversation it replaces: header, the facts strip, the analysis
 * toolbar, then the two columns — a few turns beside the inspector — and the
 * composer. A skeleton that is not the shape of its page causes the layout shift
 * it was added to prevent.
 */
export default function SessionLoading() {
  return (
    <div className="space-y-8">
      <SkeletonPageHeader withActions />
      <Skeleton className="h-20 rounded-xl" />

      <Skeleton className="h-28 rounded-xl" />

      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_26rem] lg:items-start lg:gap-6 xl:grid-cols-[minmax(0,1fr)_30rem]">
        <div className="space-y-4">
          <Skeleton className="h-4 w-40" />
          <div className="space-y-6">
            {Array.from({ length: 4 }, (_, index) => (
              <div key={index} className="flex gap-4 px-3">
                <Skeleton className="h-16 w-0.5 rounded-full" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-48" />
                  <SkeletonText lines={2} />
                </div>
              </div>
            ))}
          </div>
          <Skeleton className="h-28 rounded-xl" />
        </div>

        <Skeleton className="hidden h-[28rem] rounded-xl lg:block" />
      </div>
    </div>
  );
}
