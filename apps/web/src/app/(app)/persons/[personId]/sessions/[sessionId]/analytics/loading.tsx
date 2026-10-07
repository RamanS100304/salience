import { AnalyticsSkeleton } from '@/features/analytics/components/analytics-skeleton';

/** Shaped like the conversation's analytics, so nothing moves when it arrives. */
export default function SessionAnalyticsLoading() {
  return <AnalyticsSkeleton />;
}
