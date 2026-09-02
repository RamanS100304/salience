import { SkeletonGrid, SkeletonKpiGrid, SkeletonPageHeader } from '@/components/shared/skeletons';

/** Shaped like the dashboard, so nothing moves when the data arrives. */
export default function DashboardLoading() {
  return (
    <div className="space-y-8">
      <SkeletonPageHeader withActions />
      <SkeletonKpiGrid />
      <SkeletonGrid count={3} columns={3} height="h-44" />
    </div>
  );
}
