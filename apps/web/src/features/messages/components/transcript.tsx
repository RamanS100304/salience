'use client';

import { ChevronDown, Loader2, MessagesSquare, Upload } from 'lucide-react';
import * as React from 'react';

import { EmptyState } from '@/components/shared/empty-state';
import { ErrorState } from '@/components/shared/error-state';
import { Button } from '@/components/ui/button';
import { formatNumber } from '@/lib/format';
import type { ConversationSession, TranscriptPage } from '@/types/api';
import type { TurnSlots } from '@/types/domain';

import { useTranscript } from '../hooks/use-transcript';
import { ImportDialog } from './import-dialog';
import { MessageBubble } from './message-bubble';
import { MessageComposer } from './message-composer';

/**
 * The conversation, and everything that changes it.
 *
 * The first slice is fetched on the server and handed in, so the transcript
 * paints with the page instead of after it — there is no spinner on first load,
 * and no layout shift when the turns arrive. Everything after that is the
 * client's: later slices, the optimistic append, edits and deletions.
 *
 * Turns load forward in reading order rather than newest-first. A transcript is
 * read from the beginning — it is a conversation, not a feed — and the
 * explainability work in M5 is done by reading forward through it.
 */
interface TranscriptProps {
  session: ConversationSession;
  initialPage: TranscriptPage;
  canWrite: boolean;
  /** Passed through to the composer's closed state. See `MessageComposer`. */
  closedAction?: React.ReactNode;
  /**
   * What other features hang on each row (see `TurnSlots`). Optional: without it
   * the transcript is the plain reader it was in M3b.
   */
  turnSlots?: TurnSlots;
}

export function Transcript({
  session,
  initialPage,
  canWrite,
  closedAction,
  turnSlots,
}: TranscriptProps) {
  const [importing, setImporting] = React.useState(false);
  const { messages, error, isError, isFetching, fetchNextPage, hasNextPage, isFetchingNextPage } =
    useTranscript(session.id, initialPage);

  const loaded = messages.length;
  const total = Math.max(session.message_count, loaded);

  return (
    // From `lg` the workspace gives this section a fixed height: the list scrolls
    // inside it and the composer stays in view at its foot.
    <section
      aria-label="Transcript"
      className="space-y-4 lg:flex lg:min-h-0 lg:flex-1 lg:flex-col lg:gap-3 lg:space-y-0"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-medium">
          Transcript
          <span className="text-muted-foreground ml-2 text-xs tabular-nums">
            {hasNextPage
              ? `${formatNumber(loaded)} of ${formatNumber(total)} messages`
              : `${formatNumber(loaded)} ${loaded === 1 ? 'message' : 'messages'}`}
          </span>
          {isFetching && !isFetchingNextPage ? (
            <Loader2
              className="text-muted-foreground ml-2 inline size-3 animate-spin"
              aria-hidden
            />
          ) : null}
        </h2>

        {canWrite && session.status !== 'CLOSED' ? (
          <Button variant="outline" size="sm" onClick={() => setImporting(true)}>
            <Upload aria-hidden />
            Import transcript
          </Button>
        ) : null}
      </div>

      <div className="space-y-4 lg:relative lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-2">
        {isError ? (
          <ErrorState
            title="This transcript could not be loaded"
            error={error}
            action={
              <Button variant="outline" onClick={() => void fetchNextPage()}>
                Try again
              </Button>
            }
          />
        ) : messages.length === 0 ? (
          <EmptyState
            icon={MessagesSquare}
            title="No turns yet"
            description={
              canWrite
                ? 'Type the first message below, or import a transcript from a CSV, JSON or pasted text.'
                : 'Nothing has been recorded in this conversation yet.'
            }
            action={
              canWrite && session.status !== 'CLOSED' ? (
                <Button variant="outline" onClick={() => setImporting(true)}>
                  <Upload aria-hidden />
                  Import transcript
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <ol className="divide-border/50 divide-y">
              {messages.map((message) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  sessionId={session.id}
                  canWrite={canWrite}
                  slots={turnSlots}
                />
              ))}
            </ol>

            {hasNextPage ? (
              <div className="flex justify-center">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void fetchNextPage()}
                  disabled={isFetchingNextPage}
                  aria-busy={isFetchingNextPage}
                >
                  {isFetchingNextPage ? (
                    <Loader2 className="animate-spin" aria-hidden />
                  ) : (
                    <ChevronDown aria-hidden />
                  )}
                  Load the next {formatNumber(Math.min(50, total - loaded))} turns
                </Button>
              </div>
            ) : null}
          </>
        )}
      </div>

      <MessageComposer session={session} canWrite={canWrite} closedAction={closedAction} />

      <ImportDialog open={importing} onOpenChange={setImporting} sessionId={session.id} />
    </section>
  );
}
