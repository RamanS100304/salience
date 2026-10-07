import { ArrowRight } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { PageHeader } from '@/components/shared/page-header';
import { Button } from '@/components/ui/button';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsFilters } from '@/features/analytics/components/analytics-filters';
import { AnalyticsKpiGrid } from '@/features/analytics/components/analytics-kpis';
import { GettingStarted, RangeProblem } from '@/features/analytics/components/analytics-notices';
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
import {
  HighRiskConversations,
  HighestRiskTurn,
  RecentConversations,
} from '@/features/analytics/components/conversation-lists';
import { getOverview, rangeProblem, readAnalyticsRequest } from '@/features/analytics/queries';
import { getCurrentUser } from '@/features/auth/queries';
import { eager } from '@/lib/api/eager';
import { toSearchParams } from '@/lib/table/search-params';

export const metadata: Metadata = { title: 'Dashboard' };

interface DashboardPageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/**
 * Conversation Intelligence: everything the signed-in user may read, at a
 * glance, over a range they choose.
 *
 * One analytics request (ADR-054), started before anything is awaited, beside
 * the user and the disclaimer wording: on Neon a request is a few round trips,
 * and three of them in sequence would be most of the wait. The range lives in
 * the address, so a view can be sent to someone else as it is.
 *
 * What each role sees is decided by the API, not here: an Admin and a Reviewer
 * every subject, a Researcher their own. The page draws what comes back.
 *
 * **There is deliberately no `loading.tsx` beside this page** (nor beside
 * `/analytics` or a subject's analytics). Measured on Next 15.5.25 in M6:
 * with one, changing the range a second or more after the page loaded stalled
 * 11 times in 16 — the new payload arrived and the navigation never committed —
 * and without one, 0 in 32. A range change keeps the old figures on screen,
 * dimmed (`AnalyticsContent`), which is the behaviour wanted anyway. M3's
 * `/persons` list shows the same stall when sorting; that is recorded for a
 * later module, not changed here.
 */
export default async function DashboardPage({ searchParams }: DashboardPageProps) {
  const request = await readAnalyticsRequest(toSearchParams(await searchParams));
  const pendingOverview = eager(getOverview(request));
  const pendingDisclaimer = getDisclaimerText();
  const user = await getCurrentUser();
  const firstName = user.full_name.trim().split(/\s+/)[0] ?? user.full_name;
  const canAddPeople = user.permissions.includes('person:write');

  let overview;
  try {
    overview = await pendingOverview();
  } catch (error) {
    const problem = rangeProblem(error);
    if (!problem) throw error;
    return (
      <div className="space-y-8">
        <PageHeader title={`Welcome back, ${firstName}`} />
        <RangeProblem detail={problem} resetHref="/dashboard" />
      </div>
    );
  }

  const { kpis, range } = overview;

  return (
    <div className="space-y-8">
      <PageHeader
        title={`Welcome back, ${firstName}`}
        description="Conversation intelligence across every subject and conversation you have access to."
        actions={
          canAddPeople ? (
            <Button asChild variant={kpis.people ? 'outline' : 'default'}>
              <Link href="/persons">
                {kpis.people ? 'People' : 'Add a person'}
                <ArrowRight aria-hidden />
              </Link>
            </Button>
          ) : undefined
        }
      />

      <AnalyticsTransition>
        <AnalyticsFilters range={range} />
        <AnalyticsContent>
          <AnalyticsKpiGrid kpis={kpis} />

          {kpis.people === 0 ? (
            <GettingStarted />
          ) : (
            <>
              <div className="grid gap-6 lg:grid-cols-3">
                <RiskTrendPanel
                  className="lg:col-span-2"
                  trend={overview.trend}
                  granularity={range.granularity}
                  risk={kpis.risk}
                />
                <RiskDistributionPanel
                  distribution={overview.risk_distribution}
                  analysed={kpis.analysed}
                />
              </div>
              <div className="grid gap-6 lg:grid-cols-2">
                <EmotionPanel distribution={overview.emotion_distribution} />
                <ConfidencePanel
                  trend={overview.trend}
                  granularity={range.granularity}
                  confidence={kpis.confidence}
                />
              </div>
              <ActivityPanel activity={overview.activity} />
              <div className="grid gap-6 lg:grid-cols-2">
                <TransitionsPanel transitions={overview.transitions} />
                <div className="space-y-6">
                  <HighestRiskTurn turn={kpis.highest} timeZone={range.timezone} />
                  <HighRiskConversations
                    rows={overview.high_risk_sessions}
                    threshold={kpis.high_risk_threshold}
                    timeZone={range.timezone}
                  />
                </div>
              </div>
              <RecentConversations rows={overview.recent_sessions} timeZone={range.timezone} />
            </>
          )}
        </AnalyticsContent>
      </AnalyticsTransition>

      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
