import { CalendarX2 } from 'lucide-react';
import Link from 'next/link';

import { EmptyState } from '@/components/shared/empty-state';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { AnalyticsKpis, SessionAnalyticsHeader } from '@/types/api';

import { formatSeconds } from '../describe';

/** A range the API refused — a hand-edited address — with the way back. */
export function RangeProblem({ detail, resetHref }: { detail: string; resetHref: string }) {
  return (
    <EmptyState
      icon={CalendarX2}
      title="That range cannot be shown"
      description={detail}
      action={
        <Button asChild variant="outline">
          <Link href={resetHref}>Show the last 30 days</Link>
        </Button>
      }
    />
  );
}

const GETTING_STARTED = [
  {
    step: '01',
    title: 'Add a person',
    body: 'Each person is recorded under a code, never a name. No name, email or contact field exists anywhere in the database.',
  },
  {
    step: '02',
    title: 'Import a conversation',
    body: 'Paste a transcript or import CSV and JSON. Each message is stored in sequence with its timestamp and speaker.',
  },
  {
    step: '03',
    title: 'Analyse and review',
    body: "Each of the person's messages gets a risk level and an emotion, with the words that drove them highlighted. High-risk messages appear here until someone adds a reviewer note.",
  },
] as const;

/** For a workspace with no subjects yet: what the dashboard will show, and how to get there. */
export function GettingStarted() {
  return (
    <section className="space-y-4">
      <div className="space-y-1">
        <h2 className="text-lg font-semibold tracking-tight">Getting started</h2>
        <p className="text-muted-foreground text-sm">
          Three steps from an empty workspace to an explained conversation.
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        {GETTING_STARTED.map((item) => (
          <Card key={item.step} className="bg-surface/60">
            <CardContent className="space-y-3 p-5">
              <span className="text-primary font-mono text-xs font-medium">{item.step}</span>
              <p className="text-sm font-medium">{item.title}</p>
              <p className="text-muted-foreground text-sm leading-relaxed">{item.body}</p>
            </CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}

/** One conversation at a glance: when, how long, who spoke, and what was flagged. */
export function SessionFigures({
  session,
  kpis,
  timeZone,
}: {
  session: SessionAnalyticsHeader;
  kpis: AnalyticsKpis;
  timeZone?: string;
}) {
  const others = Math.max(kpis.turns - kpis.subject_turns, 0);
  const facts = [
    {
      label: 'When',
      value: formatDateTime(session.started_at, timeZone),
      note: session.ended_at === null ? 'Still open' : 'Closed',
    },
    {
      label: 'Length',
      value: session.duration_seconds === null ? '—' : formatSeconds(session.duration_seconds),
      note:
        session.ended_at === null
          ? 'Set when the conversation is closed'
          : `Until ${formatDateTime(session.ended_at, timeZone)}`,
    },
    {
      label: 'Messages',
      value: formatNumber(kpis.turns),
      note: `${formatNumber(kpis.subject_turns)} from the person · ${formatNumber(others)} from others`,
    },
    {
      label: 'High-risk messages',
      value: formatNumber(kpis.high_risk),
      note: kpis.high_risk
        ? kpis.unreviewed_high_risk
          ? `${formatNumber(kpis.unreviewed_high_risk)} awaiting review`
          : 'All reviewed'
        : 'None',
    },
  ];
  return (
    <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {facts.map((fact) => (
        <div key={fact.label} className="border-border bg-surface/40 rounded-xl border px-4 py-3">
          <dt className="text-muted-foreground text-xs">{fact.label}</dt>
          <dd className="mt-1 text-lg font-semibold">{fact.value}</dd>
          <dd className="text-muted-foreground mt-0.5 text-xs">{fact.note}</dd>
        </div>
      ))}
    </dl>
  );
}
