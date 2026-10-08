import { formatDateTime, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { ConversationSession } from '@/types/api';

import { SESSION_CHANNEL_LABELS } from '../schemas';

/**
 * A conversation's metadata, as a strip above its transcript.
 *
 * Deliberately not a card: the transcript is the page, and boxing four values in
 * their own panel above it pushes the first turn below the fold on a laptop.
 *
 * The duration is computed here rather than stored, and is shown as an em dash
 * while the conversation is still open. An open conversation has no duration —
 * printing the time elapsed since it started would be a number that grows while
 * nobody is talking, which is exactly the kind of provisional metric closing a
 * session exists to prevent.
 */
export function SessionFacts({
  session,
  timeZone,
  className,
}: {
  session: ConversationSession;
  /** The reader's zone (`readReaderTimeZone`), the one the transcript's times use. */
  timeZone: string;
  className?: string;
}) {
  const duration =
    session.ended_at === null
      ? null
      : new Date(session.ended_at).getTime() - new Date(session.started_at).getTime();

  return (
    <dl
      className={cn(
        'border-border grid gap-6 rounded-xl border px-6 py-4 sm:grid-cols-2 lg:grid-cols-4 lg:gap-4 lg:py-3',
        className,
      )}
    >
      <Fact label="Started" value={formatDateTime(session.started_at, timeZone)} />
      <Fact
        label="Ended"
        value={session.ended_at ? formatDateTime(session.ended_at, timeZone) : 'Still open'}
      />
      <Fact label="Duration" value={duration === null ? '—' : formatDurationLong(duration)} />
      <Fact
        label="Messages"
        value={`${formatNumber(session.message_count)} · ${SESSION_CHANNEL_LABELS[session.channel]}`}
      />
    </dl>
  );
}

/**
 * Hours and minutes, not milliseconds.
 *
 * `lib/format.ts` has `formatDuration`, and it is the wrong tool here: it exists
 * for model inference latency and tops out at seconds. A conversation lasting
 * "3600.00 s" is technically correct and unreadable.
 */
function formatDurationLong(milliseconds: number): string {
  const totalMinutes = Math.max(0, Math.round(milliseconds / 60_000));
  if (totalMinutes < 1) return 'Under a minute';

  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;

  if (hours === 0) return `${minutes} min`;
  if (minutes === 0) return `${hours} h`;
  return `${hours} h ${minutes} min`;
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground text-xs font-medium uppercase tracking-wider">
        {label}
      </dt>
      <dd className="mt-1.5 truncate text-sm font-medium">{value}</dd>
    </div>
  );
}
