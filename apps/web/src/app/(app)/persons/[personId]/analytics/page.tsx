import { ArrowLeft } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsFilters } from '@/features/analytics/components/analytics-filters';
import { AnalyticsKpiGrid } from '@/features/analytics/components/analytics-kpis';
import { RangeProblem } from '@/features/analytics/components/analytics-notices';
import {
  ActivityPanel,
  ConfidencePanel,
  EmotionPanel,
  RiskDistributionPanel,
  RiskTrendPanel,
  TransitionsPanel,
} from '@/features/analytics/components/analytics-panels';
import {
  AnalyticsContent,
  AnalyticsTransition,
} from '@/features/analytics/components/analytics-transition';
import { PersonConversations } from '@/features/analytics/components/conversation-lists';
import {
  getPersonAnalytics,
  rangeProblem,
  readAnalyticsRequest,
} from '@/features/analytics/queries';
import { eager } from '@/lib/api/eager';
import { ApiError } from '@/lib/api/problem';
import { toSearchParams } from '@/lib/table/search-params';

interface PersonAnalyticsPageProps {
  params: Promise<{ personId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export const metadata: Metadata = { title: 'Subject analytics' };

/**
 * One subject over time: the dashboard's figures for their conversations
 * alone, and one row per conversation.
 *
 * The read finds the subject under the caller's scope in the same statement
 * (ADR-054), so a subject that is not theirs and one that does not exist are the
 * same 404 here as on the subject's own page — the page has nothing to tell
 * apart, and calls `notFound()` for both. No `loading.tsx`, for the reason the
 * dashboard page gives.
 */
export default async function PersonAnalyticsPage({
  params,
  searchParams,
}: PersonAnalyticsPageProps) {
  const { personId } = await params;
  const request = await readAnalyticsRequest(toSearchParams(await searchParams));
  const pendingAnalytics = eager(getPersonAnalytics(personId, request));
  const pendingDisclaimer = getDisclaimerText();

  let analytics;
  try {
    analytics = await pendingAnalytics();
  } catch (error) {
    if (error instanceof ApiError && (error.isNotFound || error.isForbidden)) notFound();
    const problem = rangeProblem(error);
    if (!problem) throw error;
    return (
      <div className="space-y-8">
        <PageHeader title="Subject analytics" />
        <RangeProblem detail={problem} resetHref={`/persons/${personId}/analytics`} />
      </div>
    );
  }

  const { person, kpis, range } = analytics;

  return (
    <div className="space-y-8">
      <PageHeader
        title={person.code}
        description="This subject's analysed turns over time, and each of their conversations."
        eyebrow={<Badge variant="outline">Subject analytics</Badge>}
        actions={
          <Button asChild variant="outline">
            <Link href={`/persons/${person.id}`}>
              <ArrowLeft aria-hidden />
              Conversations
            </Link>
          </Button>
        }
      />

      <AnalyticsTransition>
        <AnalyticsFilters range={range} showGranularity />
        <AnalyticsContent>
          <AnalyticsKpiGrid kpis={kpis} firstCard="risk" />
          <div className="grid gap-6 lg:grid-cols-3">
            <RiskTrendPanel
              className="lg:col-span-2"
              trend={analytics.trend}
              granularity={range.granularity}
              risk={kpis.risk}
            />
            <RiskDistributionPanel
              distribution={analytics.risk_distribution}
              analysed={kpis.analysed}
            />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <EmotionPanel distribution={analytics.emotion_distribution} />
            <ConfidencePanel
              trend={analytics.trend}
              granularity={range.granularity}
              confidence={kpis.confidence}
            />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <TransitionsPanel transitions={analytics.transitions} />
            <ActivityPanel activity={analytics.activity} />
          </div>
          <PersonConversations
            personId={person.id}
            rows={analytics.sessions}
            timeZone={range.timezone}
          />
        </AnalyticsContent>
      </AnalyticsTransition>

      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
