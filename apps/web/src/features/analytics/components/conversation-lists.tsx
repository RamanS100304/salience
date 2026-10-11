import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleHelp,
  ChevronRight,
  ClipboardCheck,
  MessagesSquare,
  Minus,
} from 'lucide-react';
import Link from 'next/link';

import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import { Badge } from '@/components/ui/badge';
import { Card } from '@/components/ui/card';
import { formatDateTime, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import type {
  AttentionItem,
  FlaggedMessage,
  RiskDirection,
  SessionAnalyticsRow,
  SessionStatus,
} from '@/types/api';

import { DIRECTION_WORDS, directionSentence, plural } from '../describe';
import { type ConversationStep, peakIsUncertain, toTimeline } from '../shape';

/**
 * The lists a clinician works through (M6 review): who has a high-risk message
 * nobody has reviewed, what happened recently, which messages were flagged and
 * whether someone has looked at them, and how a person's conversations went over
 * time. Every row links to where the reader can act on it — the message itself,
 * selected in the conversation.
 *
 * "Reviewed" means the message carries a reviewer note; writing one is how a
 * clinician records that they have read it.
 */

const STATUS_LABEL: Record<SessionStatus, string> = {
  DRAFT: 'Draft',
  ACTIVE: 'Active',
  CLOSED: 'Closed',
};

export function conversationHref(row: { person_id: string; session_id: string }): string {
  return `/persons/${row.person_id}/sessions/${row.session_id}`;
}

function messageHref(message: FlaggedMessage): string {
  return `${conversationHref(message)}?turn=${message.sequence_no}`;
}

function Quote({ message }: { message: FlaggedMessage }) {
  return (
    <blockquote className="border-risk-high/60 text-foreground/90 border-l-2 pl-3 text-sm leading-relaxed">
      {message.excerpt}
      {message.excerpt_truncated ? '…' : ''}
    </blockquote>
  );
}

// ---------------------------------------------------------------- direction --
const DIRECTION_ICON = { rising: ArrowUpRight, steady: ArrowRight, falling: ArrowDownRight };

/**
 * Rising, steady or falling, as a word and an arrow (frontend invariant 6). Rising
 * is the one that asks for attention, so it alone takes the risk hue.
 */
export function DirectionBadge({
  direction,
  className,
}: {
  direction: RiskDirection | null;
  className?: string;
}) {
  if (direction === null) {
    return (
      <Badge variant="outline" className={cn('text-muted-foreground gap-1', className)}>
        <Minus className="size-3" aria-hidden />
        No comparison yet
      </Badge>
    );
  }
  const Icon = DIRECTION_ICON[direction];
  return (
    <Badge
      variant="outline"
      className={cn(
        'gap-1',
        direction === 'rising' && 'border-risk-high/50 bg-risk-high/10 text-risk-high',
        className,
      )}
      title={directionSentence(direction)}
    >
      <Icon className="size-3" aria-hidden />
      {DIRECTION_WORDS[direction]}
    </Badge>
  );
}

// ---------------------------------------------------------- needs attention --
export function NeedsAttention({
  items,
  total,
  timeZone,
}: {
  items: readonly AttentionItem[];
  /** People awaiting review in the range; the list shows the most recent few. */
  total: number;
  timeZone: string;
}) {
  return (
    <Card className="overflow-hidden p-0">
      <header className="border-border flex flex-wrap items-start justify-between gap-3 border-b px-5 py-4">
        <div className="space-y-1">
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <ClipboardCheck className="text-risk-high size-4" aria-hidden />
            Needs attention
          </h2>
          <p className="text-muted-foreground text-sm">
            People with a high-risk message that nobody has reviewed yet. Adding a reviewer note
            marks a message as reviewed.
          </p>
        </div>
        {total > items.length ? (
          <span className="text-muted-foreground text-xs">
            The {formatNumber(items.length)} most recent of {formatNumber(total)}
          </span>
        ) : null}
      </header>

      {items.length ? (
        <ul className="divide-border divide-y">
          {items.map((item) => (
            <li key={item.person_id} className="space-y-3 px-5 py-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href={`/persons/${item.person_id}/analytics`}
                    className="text-base font-semibold underline-offset-2 hover:underline"
                  >
                    {item.person_code}
                  </Link>
                  <DirectionBadge direction={item.direction} />
                  <Badge
                    variant="outline"
                    className="text-risk-high border-risk-high/40 tabular-nums"
                  >
                    {plural(item.unreviewed, 'message')} awaiting review
                  </Badge>
                </div>
                <Link
                  href={messageHref(item.latest)}
                  className="bg-primary text-primary-foreground focus-visible:ring-ring/40 inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm font-medium transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2"
                >
                  Review
                  <ChevronRight className="size-4" aria-hidden />
                </Link>
              </div>
              <Quote message={item.latest} />
              <p className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
                <span>{item.latest.session_title}</span>
                <span aria-hidden>·</span>
                <span>{formatDateTime(item.latest.sent_at, timeZone)}</span>
                <span aria-hidden>·</span>
                <EmotionChip emotion={item.latest.primary_emotion} size="sm" />
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex items-center gap-3 px-5 py-8">
          <CheckCircle2 className="text-risk-low size-5 shrink-0" aria-hidden />
          <p className="text-sm">No high-risk message is waiting for review in this range.</p>
        </div>
      )}
    </Card>
  );
}

/** "Reached High", and "uncertain" when that High is one the model was unsure of. */
function PeakLevel({ row }: { row: SessionAnalyticsRow }) {
  if (!row.peak_risk) return null;
  return (
    <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
      Reached
      <RiskBadge level={row.peak_risk} size="sm" bare />
      {peakIsUncertain(row) ? (
        <span
          className="text-risk-medium inline-flex items-center gap-1 font-medium"
          title="The model rated a message high, but was not sure, so it is not counted as high risk"
        >
          <CircleHelp className="size-3" aria-hidden />
          uncertain
        </span>
      ) : null}
    </span>
  );
}

// --------------------------------------------------------- recent conversations --
/** "4 of 4 analysed": against the person's messages, the only ones a model scores. */
function analysedOf(row: SessionAnalyticsRow): string {
  return `${formatNumber(row.analysed)} of ${formatNumber(row.subject_turns)} analysed`;
}

export function RecentConversations({
  rows,
  timeZone,
}: {
  rows: readonly SessionAnalyticsRow[];
  timeZone: string;
}) {
  return (
    <Card className="p-5">
      <header className="mb-3 flex items-start gap-3">
        <MessagesSquare className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden />
        <div className="space-y-1">
          <h2 className="text-sm font-medium">Recent conversations</h2>
          <p className="text-muted-foreground text-xs">By their latest message in this range</p>
        </div>
      </header>
      {rows.length ? (
        <ul className="-mx-3 space-y-0.5">
          {rows.map((row) => (
            <li key={row.session_id}>
              <Link
                href={conversationHref(row)}
                className="hover:bg-surface-elevated/60 focus-visible:ring-ring/40 group flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2.5 transition-colors focus-visible:outline-none focus-visible:ring-2"
              >
                {/* A floor on the title's width, so on a phone the badges wrap
                    under it rather than squeezing it to nothing. */}
                <span className="min-w-[12rem] flex-1">
                  <span className="block truncate text-sm font-medium group-hover:underline">
                    {row.title}
                  </span>
                  <span className="text-muted-foreground block truncate text-xs">
                    {row.person_code} · {formatDateTime(row.last_activity_at, timeZone)} ·{' '}
                    {STATUS_LABEL[row.status]}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  {row.unreviewed_high_risk ? (
                    <Badge
                      variant="outline"
                      className="text-risk-high border-risk-high/40 tabular-nums"
                    >
                      {formatNumber(row.unreviewed_high_risk)} to review
                    </Badge>
                  ) : null}
                  {row.peak_risk ? <PeakLevel row={row} /> : null}
                  <span className="text-muted-foreground w-24 text-right text-xs tabular-nums">
                    {analysedOf(row)}
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground py-6 text-center text-sm">
          No conversation has a message in this range.
        </p>
      )}
    </Card>
  );
}

// ---------------------------------------------------------- flagged messages --
export function FlaggedMessages({
  items,
  timeZone,
  showConversation,
  emptyText,
}: {
  items: readonly FlaggedMessage[];
  /** Absent when the reader's zone is unknown; dates then follow the server's default. */
  timeZone?: string;
  /** On a person's page each message names its conversation; on a conversation's, not. */
  showConversation: boolean;
  emptyText: string;
}) {
  return (
    <Card className="overflow-hidden p-0">
      <header className="border-border border-b px-5 py-4">
        <h2 className="text-sm font-medium">High-risk messages</h2>
        <p className="text-muted-foreground text-xs">
          {showConversation ? 'Newest first' : 'In the order they were said'} · open one to read it
          in context and add a note
        </p>
      </header>
      {items.length ? (
        <ul className="divide-border divide-y">
          {items.map((message) => (
            <li key={message.message_id}>
              <Link
                href={messageHref(message)}
                className="hover:bg-surface-elevated/50 focus-visible:ring-ring/40 block space-y-2.5 px-5 py-4 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-muted-foreground flex flex-wrap items-center gap-x-2 text-xs">
                    {showConversation ? (
                      <>
                        <span className="text-foreground font-medium">{message.session_title}</span>
                        <span aria-hidden>·</span>
                      </>
                    ) : null}
                    <span>Message {message.sequence_no}</span>
                    <span aria-hidden>·</span>
                    <span>{formatDateTime(message.sent_at, timeZone)}</span>
                  </span>
                  <span className="flex items-center gap-2">
                    <EmotionChip emotion={message.primary_emotion} size="sm" />
                    {message.reviewed ? (
                      <Badge variant="outline" className="text-risk-low border-risk-low/40 gap-1">
                        <CheckCircle2 className="size-3" aria-hidden />
                        Reviewed
                      </Badge>
                    ) : (
                      <Badge variant="outline" className="text-risk-high border-risk-high/40">
                        Awaiting review
                      </Badge>
                    )}
                  </span>
                </div>
                <Quote message={message} />
                {message.latest_note ? (
                  <p className="text-muted-foreground text-xs leading-relaxed">
                    <span className="text-foreground font-medium">
                      {message.latest_note.author_name}
                    </span>
                    {message.note_count > 1
                      ? ` (latest of ${formatNumber(message.note_count)})`
                      : ''}
                    : “{message.latest_note.excerpt}
                    {message.latest_note.excerpt_truncated ? '…' : ''}”
                  </p>
                ) : null}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex items-center gap-3 px-5 py-6">
          <CheckCircle2 className="text-risk-low size-5 shrink-0" aria-hidden />
          <p className="text-sm">{emptyText}</p>
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ timeline --
const STEP_WORDS: Record<ConversationStep, { label: string; icon: typeof ArrowUpRight }> = {
  higher: { label: 'Higher than the conversation before', icon: ArrowUpRight },
  same: { label: 'Same level as the conversation before', icon: ArrowRight },
  lower: { label: 'Lower than the conversation before', icon: ArrowDownRight },
};

/**
 * A person's conversations in the range, newest first, each with the highest
 * level it reached, its main emotion, how it compares with the one before it, and
 * what is waiting for review. Each links to its own figures and to the transcript.
 */
export function PersonTimeline({
  personId,
  rows,
  timeZone,
}: {
  personId: string;
  rows: readonly SessionAnalyticsRow[];
  timeZone: string;
}) {
  const entries = toTimeline(rows);

  return (
    <Card className="overflow-hidden p-0">
      <header className="border-border border-b px-5 py-4">
        <h2 className="text-sm font-medium">Conversations</h2>
        <p className="text-muted-foreground text-xs">
          Newest first · the highest level each reached, against the one before
        </p>
      </header>
      {entries.length ? (
        <ol className="relative px-5 py-2">
          {entries.map(({ row, step }, index) => {
            const Step = step ? STEP_WORDS[step].icon : null;
            return (
              <li key={row.session_id} className="relative flex gap-4 py-3">
                <span aria-hidden className="relative flex w-3 shrink-0 justify-center">
                  <span
                    className={cn(
                      'border-background mt-1.5 size-3 rounded-full border-2',
                      row.peak_risk === 'High'
                        ? 'bg-risk-high'
                        : row.peak_risk === 'Medium'
                          ? 'bg-risk-medium'
                          : row.peak_risk === 'Low'
                            ? 'bg-risk-low'
                            : 'bg-muted-foreground/40',
                    )}
                  />
                  {index < entries.length - 1 ? (
                    <span className="bg-border absolute top-5 h-[calc(100%+0.25rem)] w-px" />
                  ) : null}
                </span>
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Link
                      href={`/persons/${personId}/sessions/${row.session_id}/analytics`}
                      className="text-sm font-medium underline-offset-2 hover:underline"
                    >
                      {row.title}
                    </Link>
                    <span className="text-muted-foreground text-xs">
                      {formatDateTime(row.started_at, timeZone)} · {STATUS_LABEL[row.status]}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {row.peak_risk ? (
                      <PeakLevel row={row} />
                    ) : (
                      <span className="text-muted-foreground text-xs">Not analysed yet</span>
                    )}
                    {row.dominant_emotion ? (
                      <EmotionChip emotion={row.dominant_emotion} size="sm" />
                    ) : null}
                    {Step && step ? (
                      <span
                        className={cn(
                          'flex items-center gap-1 text-xs',
                          step === 'higher' ? 'text-risk-high' : 'text-muted-foreground',
                        )}
                      >
                        <Step className="size-3.5" aria-hidden />
                        {STEP_WORDS[step].label}
                      </span>
                    ) : null}
                    {row.unreviewed_high_risk ? (
                      <Badge
                        variant="outline"
                        className="text-risk-high border-risk-high/40 tabular-nums"
                      >
                        {formatNumber(row.unreviewed_high_risk)} to review
                      </Badge>
                    ) : null}
                  </div>
                  <p className="text-muted-foreground text-xs">
                    {analysedOf(row)} ·{' '}
                    <Link
                      href={`/persons/${personId}/sessions/${row.session_id}`}
                      className="underline-offset-2 hover:underline"
                    >
                      Open the transcript
                    </Link>
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <p className="text-muted-foreground px-5 py-6 text-sm">
          None of this person&apos;s conversations has a message in this range.
        </p>
      )}
    </Card>
  );
}
