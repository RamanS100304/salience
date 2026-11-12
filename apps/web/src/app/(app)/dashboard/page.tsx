import { ArrowRight } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { unstable_rethrow } from 'next/navigation';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { ErrorState } from '@/components/shared/error-state';
import { PageHeader } from '@/components/shared/page-header';
import { Button } from '@/components/ui/button';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsFilters } from '@/features/analytics/components/analytics-filters';
import { DashboardKpis } from '@/features/analytics/components/analytics-kpis';
import { GettingStarted, RangeProblem } from '@/features/analytics/components/analytics-notices';
import {
  AnalyticsContent,
  AnalyticsTransition,
} from '@/features/analytics/components/analytics-transition';
import {
  NeedsAttention,
  RecentConversations,
} from '@/features/analytics/components/conversation-lists';
import { getOverview, rangeProblem, readAnalyticsRequest } from '@/features/analytics/queries';
import { getCurrentUser } from '@/features/auth/queries';
import { LATEST_REPORTS } from '@/features/reports/list';
import { LatestReports } from '@/features/reports/components/latest-reports';
import { listReports } from '@/features/reports/queries';
import { eager } from '@/lib/api/eager';
import { toSearchParams } from '@/lib/table/search-params';

export const metadata: Metadata = { title: 'Dashboard' };

interface DashboardPageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/**
 * Who needs attention, and what happened recently, across everyone the signed-in
 * user may read, over a range they choose.
 *
 * Designed for a clinician (M6 review): the page leads with the list
 * of people with a high-risk message nobody has reviewed, each with the message
 * quoted and a link straight to it, under three counts a reader acts on; then the
 * latest conversations. The charts are on `/analytics`; the model's figures
 * (confidence, means) are not on a clinical page at all.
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
 * `/persons` list showed the same stall when sorting; M8 removed its boundary
 * (ADR-077).
 */
export default async function DashboardPage({ searchParams }: DashboardPageProps) {
  const request = await readAnalyticsRequest(toSearchParams(await searchParams));
  const pendingOverview = eager(getOverview(request));
  // Started beside the overview, not after it. A failure here costs the card,
  // never the page: the people who need attention matter more than a list of
  // PDFs (M7).
  const pendingReports = eager(listReports(LATEST_REPORTS));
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
        <PageHeader title={`Welcome, ${firstName}`} />
        <RangeProblem detail={problem} resetHref="/dashboard" />
      </div>
    );
  }

  const { kpis, range } = overview;

  return (
    <div className="space-y-8">
      <PageHeader
        title={`Welcome, ${firstName}`}
        description="Who needs attention, and what happened recently with the people you support."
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
          {kpis.people === 0 ? (
            <GettingStarted />
          ) : (
            <>
              <DashboardKpis
                kpis={kpis}
                peopleAwaitingReview={overview.people_awaiting_review}
                peopleRising={overview.people_rising}
                rising={overview.rising}
              />
              <NeedsAttention
                items={overview.attention}
                total={overview.people_awaiting_review}
                timeZone={range.timezone}
              />
              <RecentConversations rows={overview.recent_sessions} timeZone={range.timezone} />
            </>
          )}
        </AnalyticsContent>
      </AnalyticsTransition>

      <LatestReportsCard pending={pendingReports} />

      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}

/** "Latest reports", or why it could not be shown, without failing the dashboard. */
async function LatestReportsCard({ pending }: { pending: () => ReturnType<typeof listReports> }) {
  try {
    return <LatestReports initial={await pending()} />;
  } catch (error) {
    // A redirect or a not-found is Next's control flow, not a failure to show.
    unstable_rethrow(error);
    return (
      <ErrorState
        variant="bare"
        title="Latest reports could not be loaded"
        description="Everything else on this page is current. Reports are under Reports in the sidebar."
        error={error}
      />
    );
  }
}
