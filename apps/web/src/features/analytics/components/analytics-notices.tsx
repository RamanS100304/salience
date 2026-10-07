import { CalendarX2 } from 'lucide-react';
import Link from 'next/link';

import { EmptyState } from '@/components/shared/empty-state';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { SessionAnalyticsHeader, Spread } from '@/types/api';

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
    body: 'Create a pseudonymous subject. No name, email, or contact field exists anywhere in the schema — that is enforced by the database, not by policy.',
  },
  {
    step: '02',
    title: 'Import a conversation',
    body: 'Paste a transcript or import CSV and JSON. Each message is stored in sequence with its timestamp and speaker.',
  },
  {
    step: '03',
    title: 'Analyse and read the explanation',
    body: 'Every subject turn gets a risk level, an emotion, a confidence score, and the per-word weights that drove them. The figures here fill in as turns are analysed.',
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

/** One conversation's length and shape, beside its figures. */
export function SessionFigures({
  session,
  wordsPerTurn,
  timeZone,
}: {
  session: SessionAnalyticsHeader;
  wordsPerTurn: Spread;
  timeZone?: string;
}) {
  const facts = [
    {
      label: 'Length',
      value: session.duration_seconds === null ? '—' : formatSeconds(session.duration_seconds),
      note:
        session.ended_at === null
          ? 'Still open: the length is set when it is closed'
          : `${formatDateTime(session.started_at, timeZone)} to ${formatDateTime(session.ended_at, timeZone)}`,
    },
    {
      label: 'First to last turn',
      value: session.turn_span_seconds === null ? '—' : formatSeconds(session.turn_span_seconds),
      note: session.first_turn_at
        ? `From ${formatDateTime(session.first_turn_at, timeZone)}`
        : 'No turns',
    },
    {
      label: 'Words per turn',
      value:
        wordsPerTurn.mean === null ? '—' : formatNumber(Math.round(wordsPerTurn.mean * 10) / 10),
      note:
        wordsPerTurn.sd === null
          ? 'Every speaker'
          : `Every speaker · SD ${formatNumber(Math.round(wordsPerTurn.sd * 10) / 10)}`,
    },
  ];
  return (
    <dl className="grid gap-4 sm:grid-cols-3">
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
