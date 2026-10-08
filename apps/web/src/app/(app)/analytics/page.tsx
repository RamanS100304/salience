import type { Metadata } from 'next';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { PageHeader } from '@/components/shared/page-header';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsFilters } from '@/features/analytics/components/analytics-filters';
import { CaseloadKpis } from '@/features/analytics/components/analytics-kpis';
import { RangeProblem } from '@/features/analytics/components/analytics-notices';
import {
  ActivityPanel,
  EmotionTrendPanel,
  HighRiskSharePanel,
  RiskColumnsPanel,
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
 * The caseload over time: how many messages were high risk, what share that was,
 * the emotions, and when people were talking, with the periods under the
 * reader's control.
 *
 * The same one read as the dashboard (ADR-054); this page adds the choice of
 * day, week or month. Chosen for a clinician (M6 review): counts and shares in
 * plain words, no means on a 1–3 scale and no model confidence. Per person and per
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
      description="How risk and emotion changed over time across the people you support."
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
          <CaseloadKpis kpis={kpis} transitions={overview.transitions} />
          <div className="grid gap-6 lg:grid-cols-2">
            <RiskColumnsPanel trend={overview.trend} granularity={range.granularity} />
            <HighRiskSharePanel trend={overview.trend} granularity={range.granularity} />
          </div>
          <EmotionTrendPanel trend={overview.trend} granularity={range.granularity} />
          <ActivityPanel activity={overview.activity} />
        </AnalyticsContent>
      </AnalyticsTransition>
      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
