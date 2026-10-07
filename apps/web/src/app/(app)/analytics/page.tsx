import type { Metadata } from 'next';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { PageHeader } from '@/components/shared/page-header';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsFilters } from '@/features/analytics/components/analytics-filters';
import { AnalyticsKpiGrid } from '@/features/analytics/components/analytics-kpis';
import { RangeProblem } from '@/features/analytics/components/analytics-notices';
import {
  ActivityPanel,
  ConfidencePanel,
  EmotionPanel,
  RiskColumnsPanel,
  RiskDistributionPanel,
  RiskTrendPanel,
  TransitionsPanel,
} from '@/features/analytics/components/analytics-panels';
import {
  AnalyticsContent,
  AnalyticsTransition,
} from '@/features/analytics/components/analytics-transition';
import { getOverview, rangeProblem, readAnalyticsRequest } from '@/features/analytics/queries';
import { eager } from '@/lib/api/eager';
import { toSearchParams } from '@/lib/table/search-params';

export const metadata: Metadata = { title: 'Analytics' };

interface AnalyticsPageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/**
 * Risk, emotion and confidence across everything the caller may read, over
 * time, with the trend's buckets under the reader's control.
 *
 * The same one read as the dashboard (ADR-054); this page adds the choice of
 * day, week or month, and the levels per period. Per subject and per
 * conversation, the figures are one click further: the subject page and the
 * conversation page each link to their own. No `loading.tsx`, for the reason
 * the dashboard page gives.
 */
export default async function AnalyticsPage({ searchParams }: AnalyticsPageProps) {
  const request = await readAnalyticsRequest(toSearchParams(await searchParams));
  const pendingOverview = eager(getOverview(request));
  const pendingDisclaimer = getDisclaimerText();

  const header = (
    <PageHeader
      title="Analytics"
      description="Risk, emotion and confidence measured across every subject and conversation you can read."
    />
  );

  let overview;
  try {
    overview = await pendingOverview();
  } catch (error) {
    const problem = rangeProblem(error);
    if (!problem) throw error;
    return (
      <div className="space-y-8">
        {header}
        <RangeProblem detail={problem} resetHref="/analytics" />
      </div>
    );
  }

  const { kpis, range } = overview;

  return (
    <div className="space-y-8">
      {header}
      <AnalyticsTransition>
        <AnalyticsFilters range={range} showGranularity />
        <AnalyticsContent>
          <AnalyticsKpiGrid kpis={kpis} />
          <div className="grid gap-6 lg:grid-cols-3">
            <RiskColumnsPanel
              className="lg:col-span-2"
              trend={overview.trend}
              granularity={range.granularity}
            />
            <RiskDistributionPanel
              distribution={overview.risk_distribution}
              analysed={kpis.analysed}
            />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <RiskTrendPanel
              trend={overview.trend}
              granularity={range.granularity}
              risk={kpis.risk}
            />
            <ConfidencePanel
              trend={overview.trend}
              granularity={range.granularity}
              confidence={kpis.confidence}
            />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <EmotionPanel distribution={overview.emotion_distribution} />
            <TransitionsPanel transitions={overview.transitions} />
          </div>
          <ActivityPanel activity={overview.activity} />
        </AnalyticsContent>
      </AnalyticsTransition>
      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
