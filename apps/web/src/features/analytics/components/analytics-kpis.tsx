import {
  ArrowUpRight,
  ClipboardCheck,
  MessagesSquare,
  TrendingUp,
  TriangleAlert,
  UsersRound,
} from 'lucide-react';

import { KpiCard } from '@/components/shared/kpi-card';
import { formatNumber } from '@/lib/format';
import type { AnalyticsKpis, RiskTransition } from '@/types/api';

import { escalations, plural } from '../describe';

/**
 * The headline counts on each analytics page, chosen for a clinician (M6 review).
 *
 * Every card is a count of people, conversations or messages that a reader can
 * act on, and says what it counts in words. No means, no spreads, no confidence
 * percentages: those belong to the model's evaluation, not to someone deciding
 * who to call back. "High risk" is the reader's own threshold (ADR-056), which
 * the conversation view explains where it matters.
 */

function Grid({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <section aria-label={label} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {children}
    </section>
  );
}

/** The dashboard: who is waiting, who is getting worse, how much happened. */
export function DashboardKpis({
  kpis,
  peopleAwaitingReview,
  peopleRising,
}: {
  kpis: AnalyticsKpis;
  peopleAwaitingReview: number;
  peopleRising: number;
}) {
  return (
    <Grid label="Key figures">
      <KpiCard
        label="Awaiting review"
        icon={ClipboardCheck}
        accentClassName={kpis.unreviewed_high_risk ? 'text-risk-high' : undefined}
        value={kpis.unreviewed_high_risk}
        description={
          kpis.unreviewed_high_risk
            ? `High-risk messages with no reviewer note, from ${plural(peopleAwaitingReview, 'person', 'people')}`
            : 'Every high-risk message in this range has a reviewer note'
        }
      />
      <KpiCard
        label="Risk rising"
        icon={TrendingUp}
        value={peopleRising}
        description={`${peopleRising === 1 ? 'Person' : 'People'} whose latest conversation reached a higher level than the one before`}
      />
      <KpiCard
        label="Conversations"
        icon={MessagesSquare}
        value={kpis.sessions_active}
        description={`With ${plural(kpis.people_active, 'person', 'people')} in this range`}
      />
    </Grid>
  );
}

/** The caseload over time: how many people, how much was analysed, how much was high risk. */
export function CaseloadKpis({
  kpis,
  transitions,
}: {
  kpis: AnalyticsKpis;
  transitions: readonly RiskTransition[];
}) {
  const escalated = escalations(transitions);
  return (
    <section aria-label="Key figures" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <KpiCard
        label="People"
        icon={UsersRound}
        value={kpis.people_active}
        description={`With messages in this range, of ${formatNumber(kpis.people)} in your caseload`}
      />
      <KpiCard
        label="Messages analysed"
        icon={MessagesSquare}
        value={kpis.analysed}
        description={
          kpis.subject_turns === 0
            ? 'No messages from the people you support in this range'
            : `Of ${plural(kpis.subject_turns, 'message')} from the people you support${
                kpis.awaiting ? ` · ${formatNumber(kpis.awaiting)} not analysed yet` : ''
              }`
        }
      />
      <KpiCard
        label="High-risk messages"
        icon={TriangleAlert}
        accentClassName="text-risk-high"
        value={kpis.high_risk}
        description={
          kpis.high_risk
            ? `${formatNumber(kpis.unreviewed_high_risk)} of them awaiting review`
            : 'None in this range'
        }
      />
      <KpiCard
        label="Escalations to high"
        icon={ArrowUpRight}
        value={escalated}
        description="Times a conversation moved up to high risk from a lower level"
      />
    </section>
  );
}

/** One person over the range: their conversations, and what is flagged and waiting. */
export function PersonKpis({ kpis }: { kpis: AnalyticsKpis }) {
  return (
    <Grid label="Key figures">
      <KpiCard
        label="Conversations"
        icon={MessagesSquare}
        value={kpis.sessions_active}
        description={`${plural(kpis.analysed, 'message')} analysed in this range`}
      />
      <KpiCard
        label="High-risk messages"
        icon={TriangleAlert}
        accentClassName="text-risk-high"
        value={kpis.high_risk}
        description={kpis.high_risk ? 'Listed below, newest first' : 'None in this range'}
      />
      <KpiCard
        label="Awaiting review"
        icon={ClipboardCheck}
        accentClassName={kpis.unreviewed_high_risk ? 'text-risk-high' : undefined}
        value={kpis.unreviewed_high_risk}
        description={
          kpis.unreviewed_high_risk
            ? 'High-risk messages with no reviewer note yet'
            : 'Every high-risk message has a reviewer note'
        }
      />
    </Grid>
  );
}
