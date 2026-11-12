import {
  ArrowUpRight,
  ClipboardCheck,
  MessagesSquare,
  TrendingUp,
  TriangleAlert,
  UsersRound,
} from 'lucide-react';

import Link from 'next/link';

import { KpiCard } from '@/components/shared/kpi-card';
import { formatNumber } from '@/lib/format';
import type { AnalyticsKpis, RiskTransition, RisingPerson } from '@/types/api';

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
  rising,
}: {
  kpis: AnalyticsKpis;
  peopleAwaitingReview: number;
  peopleRising: number;
  /** Who they are (M8): the highest latest peak first, at most eight. */
  rising: readonly RisingPerson[];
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
        description={
          rising.length > 0 ? (
            <RisingNames rising={rising} total={peopleRising} />
          ) : (
            'No one whose latest conversation reached a higher level than the one before'
          )
        }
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

/**
 * Who "Risk rising" counts (M8; it said only how many until then). Each name
 * opens the person's timeline, where the two conversations compared are side
 * by side with their levels. The levels are not repeated here: a peak can be
 * an uncertain rating, and a level shown without that mark is the
 * disagreement the M6 review removed (ADR-063).
 */
function RisingNames({ rising, total }: { rising: readonly RisingPerson[]; total: number }) {
  return (
    <span className="block space-y-1.5">
      <span className="block">Latest conversation reached a higher level than the one before:</span>
      <span role="list" aria-label="People whose risk is rising" className="flex flex-wrap gap-1.5">
        {rising.map((person) => (
          <span role="listitem" key={person.person_id}>
            <Link
              href={`/persons/${person.person_id}/analytics`}
              className="border-border bg-surface-elevated text-foreground hover:border-risk-high/40 focus-visible:ring-ring/50 inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-medium focus-visible:outline-none focus-visible:ring-2"
            >
              {person.person_code}
              <ArrowUpRight aria-hidden className="text-risk-high size-3" />
            </Link>
          </span>
        ))}
        {total > rising.length ? (
          <span role="listitem" className="text-muted-foreground self-center">
            and {formatNumber(total - rising.length)} more
          </span>
        ) : null}
      </span>
    </span>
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
