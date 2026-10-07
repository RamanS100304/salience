import { ArrowUpRight, MessagesSquare, TriangleAlert } from 'lucide-react';
import Link from 'next/link';

import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { formatConfidence, formatDateTime, formatNumber } from '@/lib/format';
import type { SessionAnalyticsRow, SessionStatus, TurnReference } from '@/types/api';

import { formatScore } from '../describe';

/**
 * The dashboard's two lists of conversations, and the turn named beside the
 * highest risk. Each row links to where the reader can act on it: the
 * conversation's workspace, and for a single turn, that turn selected in it.
 */

const STATUS_LABEL: Record<SessionStatus, string> = {
  DRAFT: 'Draft',
  ACTIVE: 'Active',
  CLOSED: 'Closed',
};

export function conversationHref(row: { person_id: string; session_id: string }): string {
  return `/persons/${row.person_id}/sessions/${row.session_id}`;
}

/**
 * "4 of 5 analysed": read against the subject's turns, the only ones a model
 * scores. Against every turn, a conversation with counsellor turns would look
 * as if some of its turns were still waiting.
 */
function analysedOf(row: SessionAnalyticsRow): string {
  return `${formatNumber(row.analysed)} of ${formatNumber(row.subject_turns)} analysed`;
}

function Row({ row, timeZone }: { row: SessionAnalyticsRow; timeZone: string }) {
  return (
    <li>
      <Link
        href={conversationHref(row)}
        className="hover:bg-surface-elevated/60 focus-visible:ring-ring/40 group flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2.5 transition-colors focus-visible:outline-none focus-visible:ring-2"
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium group-hover:underline">
            {row.title}
          </span>
          <span className="text-muted-foreground block truncate text-xs">
            {row.person_code} · {formatDateTime(row.last_activity_at, timeZone)} ·{' '}
            {STATUS_LABEL[row.status]}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {row.peak_risk ? (
            <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
              Highest
              <RiskBadge level={row.peak_risk} size="sm" bare />
            </span>
          ) : null}
          {row.dominant_emotion ? <EmotionChip emotion={row.dominant_emotion} size="sm" /> : null}
          <span className="text-muted-foreground w-24 text-right text-xs tabular-nums">
            {analysedOf(row)}
          </span>
        </span>
      </Link>
    </li>
  );
}

function ListCard({
  title,
  description,
  icon: Icon,
  rows,
  empty,
  timeZone,
}: {
  title: string;
  description: string;
  icon: typeof MessagesSquare;
  rows: readonly SessionAnalyticsRow[];
  empty: string;
  timeZone: string;
}) {
  return (
    <Card className="bg-surface/60 p-5">
      <header className="mb-3 flex items-start gap-3">
        <Icon className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden />
        <div className="space-y-1">
          <h2 className="text-sm font-medium">{title}</h2>
          <p className="text-muted-foreground text-xs">{description}</p>
        </div>
      </header>
      {rows.length ? (
        <ul className="-mx-3 space-y-0.5">
          {rows.map((row) => (
            <Row key={row.session_id} row={row} timeZone={timeZone} />
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground py-6 text-center text-sm">{empty}</p>
      )}
    </Card>
  );
}

export function RecentConversations({
  rows,
  timeZone,
}: {
  rows: readonly SessionAnalyticsRow[];
  timeZone: string;
}) {
  return (
    <ListCard
      title="Recent conversations"
      description="By their latest turn in this range"
      icon={MessagesSquare}
      rows={rows}
      empty="No conversation has a turn in this range."
      timeZone={timeZone}
    />
  );
}

export function HighRiskConversations({
  rows,
  threshold,
  timeZone,
}: {
  rows: readonly SessionAnalyticsRow[];
  threshold: number;
  timeZone: string;
}) {
  return (
    <ListCard
      title="High-risk conversations"
      description={`Most turns rated High with at least ${formatConfidence(threshold)} confidence`}
      icon={TriangleAlert}
      rows={rows}
      empty="No turn in this range was rated High at your threshold."
      timeZone={timeZone}
    />
  );
}

/**
 * The turn the model rated highest in this scope, quoted, with a link to it in
 * the workspace. Shown only when that turn is above Low: naming a Low turn as
 * "the highest risk" would make a finding out of nothing.
 */
export function HighestRiskTurn({
  turn,
  timeZone,
}: {
  turn: TurnReference | null;
  timeZone: string;
}) {
  if (!turn || turn.risk_level === 'Low') return null;
  const href = `${conversationHref(turn)}?turn=${turn.sequence_no}`;
  return (
    <Card className="bg-surface/60 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-sm font-medium">Highest-rated turn</h2>
          <p className="text-muted-foreground text-xs">
            {turn.person_code} · {turn.session_title} · turn {turn.sequence_no} ·{' '}
            {formatDateTime(turn.sent_at, timeZone)}
          </p>
        </div>
        <span className="flex items-center gap-2">
          <RiskBadge level={turn.risk_level} size="sm" />
          <Badge variant="outline" className="tabular-nums">
            {formatConfidence(turn.risk_confidence)} confidence
          </Badge>
          <EmotionChip emotion={turn.primary_emotion} size="sm" />
        </span>
      </div>
      <blockquote className="border-border text-foreground/90 mt-3 border-l-2 pl-3 text-sm leading-relaxed">
        {turn.excerpt}
        {turn.excerpt_truncated ? '…' : ''}
      </blockquote>
      <Link
        href={href}
        className="text-primary mt-3 inline-flex items-center gap-1 text-sm font-medium underline-offset-2 hover:underline"
      >
        Open this turn and what drove it
        <ArrowUpRight className="size-3.5" aria-hidden />
      </Link>
    </Card>
  );
}

/** One subject's conversations, as rows of figures, each linking to its own analytics. */
export function PersonConversations({
  personId,
  rows,
  timeZone,
}: {
  personId: string;
  rows: readonly SessionAnalyticsRow[];
  timeZone: string;
}) {
  return (
    <Card className="bg-surface/60 overflow-hidden p-0">
      <header className="px-5 pb-3 pt-5">
        <h2 className="text-sm font-medium">Conversations in this range</h2>
        <p className="text-muted-foreground text-xs">
          Oldest first · each links to its own figures
        </p>
      </header>
      {rows.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-muted-foreground border-border border-y text-xs">
              <tr>
                <th scope="col" className="px-5 py-2 font-medium">
                  Conversation
                </th>
                <th scope="col" className="px-3 py-2 text-right font-medium">
                  Analysed
                </th>
                <th scope="col" className="px-3 py-2 text-right font-medium">
                  High-risk
                </th>
                <th scope="col" className="px-3 py-2 text-right font-medium">
                  Mean risk
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Highest
                </th>
                <th scope="col" className="px-5 py-2 font-medium">
                  Most frequent
                </th>
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {rows.map((row) => (
                <tr key={row.session_id}>
                  <td className="px-5 py-2.5">
                    <Link
                      href={`/persons/${personId}/sessions/${row.session_id}/analytics`}
                      className="font-medium underline-offset-2 hover:underline"
                    >
                      {row.title}
                    </Link>
                    <span className="text-muted-foreground block text-xs">
                      {formatDateTime(row.started_at, timeZone)} · {STATUS_LABEL[row.status]}
                    </span>
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatNumber(row.analysed)} of {formatNumber(row.subject_turns)}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatNumber(row.high_risk)}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {row.risk_mean === null ? '—' : formatScore(row.risk_mean)}
                  </td>
                  <td className="px-3 py-2.5">
                    {row.peak_risk ? <RiskBadge level={row.peak_risk} size="sm" bare /> : '—'}
                  </td>
                  <td className="px-5 py-2.5">
                    {row.dominant_emotion ? (
                      <EmotionChip emotion={row.dominant_emotion} size="sm" />
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-muted-foreground px-5 pb-6 text-sm">
          None of this subject&apos;s conversations has a turn in this range.
        </p>
      )}
    </Card>
  );
}
