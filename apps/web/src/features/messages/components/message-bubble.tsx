'use client';

import { Loader2, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import * as React from 'react';

import { ConfirmDialog } from '@/components/shared/confirm-dialog';
import { SPEAKER_RAIL, SpeakerBadge } from '@/components/shared/speaker-badge';
import { useTurnSelection } from '@/components/shared/turn-selection';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDateTime } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { TranscriptMessage } from '@/types/api';
import type { TurnSlots } from '@/types/domain';

import { isOptimistic } from '../api';
import { useDeleteMessage } from '../hooks/use-transcript';
import { MessageEditDialog } from './message-edit-dialog';

/**
 * One turn.
 *
 * A full-width row with a speaker rail rather than left/right chat bubbles.
 * Chat bubbles are the wrong shape for this product: a transcript here is read
 * for analysis, alternating alignment halves the line length for no gain, and
 * M5 hangs an explainability panel and per-word highlights off this same row.
 * A uniform row is the substrate that supports that; a bubble is not.
 *
 * The sequence number is shown because it is the transcript's stable identity.
 * A report generated in October refers to "turn 12", and being able to find turn
 * 12 on the screen is what makes that report checkable.
 *
 * ## What the analysis workspace adds (M5b)
 *
 * Two things, both optional, so a row without them is exactly the M3b row:
 *
 * * **Slots.** `slots.meta` renders inside the header line and `slots.footer`
 *   under the text. They are component references handed down by the page — this
 *   file does not know what analysis is (frontend invariant 11).
 * * **Selection.** If a `TurnSelectionProvider` is above, the turn number becomes
 *   a button and a click on the row selects it. Clicks on anything interactive,
 *   and the end of a text selection, are left alone: dragging across a sentence
 *   to copy it must not also change which turn is inspected.
 */
interface MessageBubbleProps {
  message: TranscriptMessage;
  sessionId: string;
  canWrite: boolean;
  slots?: TurnSlots;
}

/** Elements a click on the row must leave alone. */
const INTERACTIVE = 'button, a, input, textarea, select, [role="menuitem"], [data-no-select]';

export function MessageBubble({ message, sessionId, canWrite, slots }: MessageBubbleProps) {
  const timeZone = useReaderTimeZone();
  const [editing, setEditing] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);
  const remove = useDeleteMessage(sessionId);
  const selection = useTurnSelection();
  const rowRef = React.useRef<HTMLLIElement>(null);

  const pending = isOptimistic(message);
  const selected = selection?.selectedSequence === message.sequence_no && !pending;
  const Meta = slots?.meta;
  const Footer = slots?.footer;

  // Keep a keyboard-selected turn on screen. `nearest` does nothing for a row
  // that is already fully visible, so a click never makes the page jump.
  React.useEffect(() => {
    if (selected) rowRef.current?.scrollIntoView({ block: 'nearest' });
  }, [selected]);

  function handleRowClick(event: React.MouseEvent<HTMLLIElement>) {
    if (!selection || pending) return;
    if ((event.target as HTMLElement).closest(INTERACTIVE)) return;
    const range = window.getSelection();
    if (range && !range.isCollapsed) return;
    selection.select(message.sequence_no);
  }

  return (
    <li
      ref={rowRef}
      onClick={handleRowClick}
      aria-current={selected ? 'true' : undefined}
      className={cn(
        'group relative flex gap-4 rounded-lg px-3 py-3 transition-colors',
        'hover:bg-accent/30',
        selection && !pending && 'cursor-pointer',
        selected && 'bg-accent/50 ring-primary/40 hover:bg-accent/50 ring-1 ring-inset',
        pending && 'opacity-60',
      )}
      aria-busy={pending || undefined}
    >
      <span
        className={cn('w-0.5 shrink-0 rounded-full', SPEAKER_RAIL[message.speaker])}
        aria-hidden
      />

      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          {selection && !pending ? (
            <button
              type="button"
              aria-pressed={selected}
              aria-label={`Inspect message ${message.sequence_no}`}
              onClick={() => selection.select(message.sequence_no)}
              className={cn(
                'focus-visible:ring-ring/50 rounded px-1 font-mono text-xs tabular-nums transition-colors focus-visible:outline-none focus-visible:ring-2',
                selected
                  ? 'text-primary font-semibold'
                  : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {message.sequence_no}
            </button>
          ) : (
            <span className="text-muted-foreground font-mono text-xs tabular-nums">
              {pending ? '···' : message.sequence_no}
            </span>
          )}
          <SpeakerBadge speaker={message.speaker} />
          <time
            dateTime={message.sent_at}
            className="text-muted-foreground text-xs"
            title={formatDateTime(message.sent_at, timeZone)}
          >
            {formatDateTime(message.sent_at, timeZone)}
          </time>

          {pending ? (
            <span className="text-muted-foreground inline-flex items-center gap-1.5 text-xs">
              <Loader2 className="size-3 animate-spin" aria-hidden />
              Sending
            </span>
          ) : Meta ? (
            <Meta message={message} />
          ) : null}
        </div>

        <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{message.content}</p>

        {Footer && !pending ? <Footer message={message} /> : null}
      </div>

      {canWrite && !pending ? (
        <div className="opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                className="size-8"
                aria-label={`Actions for message ${message.sequence_no}`}
              >
                <MoreHorizontal aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => setEditing(true)}>
                <Pencil aria-hidden />
                Edit
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => setConfirming(true)}
                className="text-destructive focus:text-destructive"
              >
                <Trash2 aria-hidden />
                Delete
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      ) : null}

      {editing ? (
        <MessageEditDialog
          open={editing}
          onOpenChange={setEditing}
          sessionId={sessionId}
          message={message}
        />
      ) : null}

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Delete message ${message.sequence_no}?`}
        description={
          <>
            The turn is archived rather than destroyed, and its position is never reissued — turn{' '}
            {message.sequence_no} will not come to mean something else later, so an earlier report
            and a later one cannot disagree about what it was.
          </>
        }
        confirmLabel="Delete turn"
        onConfirm={() => remove.mutateAsync(message.id)}
      />
    </li>
  );
}
