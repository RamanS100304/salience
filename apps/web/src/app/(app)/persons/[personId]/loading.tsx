import { SkeletonPageHeader, SkeletonTable } from '@/components/shared/skeletons';
import { Skeleton } from '@/components/ui/skeleton';

export default function PersonLoading() {
  return (
    <div className="space-y-8">
      <SkeletonPageHeader withActions />
      <Skeleton className="h-32 rounded-xl" />
      <div className="space-y-4">
        <Skeleton className="h-4 w-32" />
        <SkeletonTable rows={5} columns={5} />
      </div>
    </div>
  );
}
