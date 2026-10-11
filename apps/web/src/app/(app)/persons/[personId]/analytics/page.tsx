import { ArrowLeft } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { PageHeader } from '@/components/shared/page-header';
import { CrumbName } from '@/components/layout/crumb-names';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsFilters } from '@/features/analytics/components/analytics-filters';
import { PersonKpis } from '@/features/analytics/components/analytics-kpis';
import { RangeProblem } from '@/features/analytics/components/analytics-notices';
import { EmotionSummary } from '@/features/analytics/components/analytics-panels';
import {
  AnalyticsContent,
  AnalyticsTransition,
} from '@/features/analytics/components/analytics-transition';
import {
  DirectionBadge,
  FlaggedMessages,
  PersonTimeline,
} from '@/features/analytics/components/conversation-lists';
import { directionSentence } from '@/features/analytics/describe';
import { describeRange } from '@/features/analytics/range';
import {
  getPersonAnalytics,
  rangeProblem,
  readAnalyticsRequest,
} from '@/features/analytics/queries';
import { ReportButton } from '@/features/reports/components/report-button';
import { eager } from '@/lib/api/eager';
import { ApiError } from '@/lib/api/problem';
import { toSearchParams } from '@/lib/table/search-params';

interface PersonAnalyticsPageProps {
  params: Promise<{ personId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export const metadata: Metadata = { title: 'Person timeline' };

/**
 * One person over time, as a clinician reads them (M6 review): which way their
 * risk is going compared with last time, each conversation with the highest
 * level it reached, the high-risk messages quoted with whether someone has
 * reviewed them, and the emotions that came up.
 *
 * The read finds the person under the caller's scope in the same statement
 * (ADR-054), so a person who is not theirs and one that does not exist are the
 * same 404 here as on the person's own page — the page has nothing to tell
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
        <PageHeader title="Person timeline" />
        <RangeProblem detail={problem} resetHref={`/persons/${personId}/analytics`} />
      </div>
    );
  }

  const { person, kpis, range } = analytics;

  return (
    <div className="space-y-8">
      <CrumbName id={person.id} label={person.code} />
      <PageHeader
        title={person.code}
        description="Their conversations over time, and the messages that were flagged."
        eyebrow={<Badge variant="outline">Person timeline</Badge>}
        actions={
          <>
            <Button asChild variant="outline">
              <Link href={`/persons/${person.id}`}>
                <ArrowLeft aria-hidden />
                Conversations
              </Link>
            </Button>
            {/* The report covers exactly the range on screen: its dates and
                buckets are sent, not left to the API's default (M7). */}
            <ReportButton
              draft={{
                scope: 'PERSON',
                person_id: person.id,
                start_date: range.start_date,
                end_date: range.end_date,
                granularity: range.granularity,
              }}
              title={`Report on ${person.code}`}
              description={`Their timeline over ${describeRange(range)}, as on screen.`}
            />
          </>
        }
      />

      <section
        aria-label="Direction"
        className="border-border bg-surface/40 flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3"
      >
        <DirectionBadge direction={analytics.direction} className="text-sm" />
        <p className="text-muted-foreground text-sm">{directionSentence(analytics.direction)}</p>
      </section>

      <AnalyticsTransition>
        <AnalyticsFilters range={range} />
        <AnalyticsContent>
          <PersonKpis kpis={kpis} />
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="space-y-6 lg:col-span-2">
              <PersonTimeline
                personId={person.id}
                rows={analytics.sessions}
                timeZone={range.timezone}
              />
              <FlaggedMessages
                items={analytics.flagged}
                timeZone={range.timezone}
                showConversation
                emptyText="No message from this person was rated high risk in this range."
              />
            </div>
            <EmotionSummary distribution={analytics.emotion_distribution} />
          </div>
        </AnalyticsContent>
      </AnalyticsTransition>

      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
