import { SkeletonPageHeader, SkeletonTable } from '@/components/shared/skeletons';

export default function PersonsLoading() {
  return (
    <div className="space-y-8">
      <SkeletonPageHeader withActions />
      <SkeletonTable rows={6} columns={6} />
    </div>
  );
}
